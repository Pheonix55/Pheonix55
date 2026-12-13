"""Publish only aggregate GitHub profile metrics, in light and dark SVGs."""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import category
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = "https://api.github.com/graphql"
PROFILE_QUERY = """query ProfileMetrics($from: DateTime!, $to: DateTime!) {
  viewer {
    login
    createdAt
    repositories(first: 1, privacy: PUBLIC, ownerAffiliations: [OWNER]) { totalCount }
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount contributionLevel } }
      }
      totalCommitContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      restrictedContributionsCount
    }
  }
}"""
HISTORY_QUERY = """query HistoricalMetrics($from: DateTime!, $to: DateTime!) {
  viewer {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar { totalContributions }
    }
  }
}"""
PALETTES = {
    "light": ("#ffffff", "#d2d8dc", "#203B4E", "#506574",
              ("#edf1f2", "#cdeeed", "#83dcdb", "#07BAB9", "#203B4E")),
    "dark": ("#161b22", "#30363d", "#e6edf3", "#9eacba",
             ("#212830", "#174348", "#246b70", "#07BAB9", "#83dcdb")),
}
LEVELS = ("NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE")
ONE_SECOND = timedelta(seconds=1)


class MetricsError(RuntimeError):
    """An error whose message is safe to print in Actions logs."""


def count(value):
    """Reject missing or invalid numbers instead of publishing invented zeros."""
    if type(value) is not int or value < 0:
        raise ValueError("Invalid contribution count.")
    return value


def timestamp(value):
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def midnight(day):
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)


class NoRedirect(HTTPRedirectHandler):
    """Never forward credentials to a redirect destination."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def graphql(token, query, start, end, login, private):
    """Request numeric aggregates only. Never log API responses or credentials."""
    variables = {"from": timestamp(start), "to": timestamp(end)}
    field = "viewer" if private else "user"
    if not private:
        query = query.replace("($from:", "($login: String!, $from:").replace("viewer {", "user(login: $login) {")
        variables["login"] = login
    request = Request(
        ENDPOINT,
        data=json.dumps({"query": query, "variables": variables}).encode("utf-8"),
        headers={"Authorization": "Bearer " + token,
                 "Content-Type": "application/json",
                 "User-Agent": "github-profile-studio"},
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=45) as response:
            if private:
                scopes = {scope.strip() for scope in response.headers.get("X-OAuth-Scopes", "").split(",")
                          if scope.strip()}
                if scopes != {"read:user"}:
                    raise MetricsError("GitHub did not confirm a classic PAT with only read:user scope.")
            payload = json.load(response)
    except HTTPError as error:
        raise MetricsError(f"GitHub API HTTP {error.code}. Check token expiry and permissions.") from None
    except URLError:
        raise MetricsError("GitHub API connection failed.") from None
    except (ValueError, TimeoutError):
        raise MetricsError("GitHub API returned an unreadable response.") from None
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or payload.get("errors") or not isinstance(data.get(field), dict):
        raise MetricsError("GitHub GraphQL returned incomplete data.")
    return data[field]


def fetch_metrics(token, now, login, private):
    """Collect one rolling 365-day range and non-overlapping calendar years."""
    today = now.date()
    first_day = today - timedelta(days=364)
    viewer = graphql(token, PROFILE_QUERY, midnight(first_day), now, login, private)
    if viewer["login"].casefold() != login.casefold():
        raise MetricsError("GitHub returned an unexpected account.")
    created = datetime.fromisoformat(viewer["createdAt"].replace("Z", "+00:00"))
    if created.tzinfo is None:
        raise MetricsError("Unexpected GitHub account creation timestamp.")
    created = created.astimezone(timezone.utc)
    if created.year < 2007 or created > now:
        raise MetricsError("Unexpected GitHub account creation timestamp.")
    collection = viewer["contributionsCollection"]
    calendar = collection["contributionCalendar"]
    annual = count(calendar["totalContributions"])
    days = {}
    for week in calendar["weeks"]:
        for entry in week["contributionDays"]:
            day = date.fromisoformat(entry["date"])
            if not first_day <= day <= today:
                continue
            value = count(entry["contributionCount"])
            level = entry["contributionLevel"]
            if day in days or level not in LEVELS or (value == 0) != (level == "NONE"):
                raise MetricsError("Invalid contribution calendar.")
            days[day] = (value, LEVELS.index(level))
    required_start = max(first_day, created.date())
    if any(required_start + timedelta(days=offset) not in days
           for offset in range((today - required_start).days + 1)):
        raise MetricsError("GitHub returned an incomplete contribution calendar.")
    if sum(value for value, _ in days.values()) != annual:
        raise MetricsError("Calendar totals disagree. Previous SVGs retained.")
    rolling_by_year = {}
    for day, (value, _) in days.items():
        rolling_by_year[day.year] = rolling_by_year.get(day.year, 0) + value
    years = {}
    # GitHub's bounds are inclusive. Limit requests to 365 dates, even in leap years.
    for year in range(created.year, today.year + 1):
        start = max(midnight(date(year, 1, 1)), created)
        end = now if year == today.year else midnight(date(year + 1, 1, 1)) - ONE_SECOND
        total = 0
        while start <= end:
            last = min(end, midnight(start.date() + timedelta(days=365)) - ONE_SECOND)
            history = graphql(token, HISTORY_QUERY, start, last, login, private)
            total += count(history["contributionsCollection"]["contributionCalendar"]["totalContributions"])
            start = last + ONE_SECOND
        if total < rolling_by_year.get(year, 0):
            raise MetricsError("Historical totals disagree. Previous SVGs retained.")
        years[year] = total
    if not years or sum(years.values()) < annual:
        raise MetricsError("Historical totals disagree. Previous SVGs retained.")
    return {
        "created_year": created.year,
        "private_mode": private,
        "annual": annual,
        "commits": count(collection["totalCommitContributions"]),
        "pull_requests": count(collection["totalPullRequestContributions"]),
        "reviews": count(collection["totalPullRequestReviewContributions"]),
        # Restricted means inaccessible to this token, not all private activity.
        "restricted": count(collection["restrictedContributionsCount"]),
        "public_repos": count(viewer["repositories"]["totalCount"]),
        "active_days": sum(value > 0 for value, _ in days.values()),
        "first_day": first_day,
        "today": today,
        "days": days,
        "years": years,
    }


def fit_text(value, width, size, spacing=0):
    """Constrain long text to its SVG slot without stretching short labels."""
    units = 0
    for char in value:
        if category(char)[0] == "M":
            continue
        if char in " ilI.,'!|:;":
            units += .4
        elif not char.isascii() or char in "MWmw@%":
            units += 1.1
        else:
            units += .8 if char.isupper() else .65
    estimated = units * size + max(0, spacing) * len(value)
    return f' textLength="{width:g}" lengthAdjust="spacingAndGlyphs"' if estimated > width else ""


def render(data, theme, now):
    """Render only validated counts, dates, and fixed labels; no repository details."""
    background, border, primary, muted, heat = PALETTES[theme]
    years = data["years"]
    # Preserve the brand palette and 960px layout from Adaptive Edition.
    height = 500
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{height}" viewBox="0 0 960 {height}" role="img" aria-label="GitHub contribution metrics">',
             f'<rect x="1" y="1" width="958" height="{height-2}" rx="8" fill="{background}" stroke="{border}"/>',
             '<g font-family="Arial,Helvetica,sans-serif">',
             '<rect x="28" y="18" width="24" height="3" fill="#07BAB9"/>']

    def text(x, y, value, size=12, color=muted, weight=400, anchor="start", width=None):
        value = str(value)
        fit = fit_text(value, width, size) if width is not None else ""
        parts.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}"{fit}>{escape(value)}</text>')

    text(28, 43, "Engineering activity", 22, primary, 600)
    text(28, 62, "Public + private activity available through GitHub" if data["private_mode"] else "Activity visible to the workflow token", 12)
    metrics = [
        (sum(years.values()), "LIFETIME CONTRIBUTIONS"),
        (data["annual"], "CONTRIBUTIONS / 365 DAYS"),
        (data["commits"], "COMMIT CONTRIBUTIONS / 365D"),
        (data["active_days"], "ACTIVE DAYS / 365 DAYS"),
        (data["pull_requests"], "PULL REQUESTS / 365 DAYS"),
        (data["reviews"], "PR REVIEWS / 365 DAYS"),
        (data["public_repos"], "PUBLIC REPOSITORIES"),
        (data["created_year"], "GITHUB MEMBER SINCE"),
    ]
    for i, (value, label) in enumerate(metrics):
        x, y = 28 + (i % 4) * 228, 97 + (i // 4) * 65
        if i % 4:
            parts.append(f'<path d="M{x-10} {y-24}V{y+23}" stroke="{border}"/>')
        text(x, y, str(value) if i == 7 else f"{value:,}", 25, primary, 700)
        text(x, y+20, label, 10)
    text(28, 211, "Contribution calendar / last 365 days (UTC)")
    # Align columns to Sundays and leave dates before account creation blank if omitted by GitHub.
    first = data["first_day"]
    sunday = first - timedelta(days=(first.weekday()+1) % 7)
    for offset in range((data["today"]-first).days+1):
        day = first + timedelta(days=offset)
        column, row = divmod((day-sunday).days, 7)
        if day not in data["days"]:
            continue
        _, level = data["days"][day]
        parts.append(f'<rect x="{28+column*16.8:.1f}" y="{223+row*13}" width="12" height="10" rx="2" fill="{heat[level]}"/>')
    text(28, 331, "Contributions by calendar year", 15, primary, 600)
    max_count = max(1, max(years.values()))
    slot = 904 / len(years)
    for i, (year, value) in enumerate(sorted(years.items())):
        center = 28 + (i + 0.5) * slot
        base = 421
        bar = 60 * value / max_count
        parts.append(f'<rect x="{center-min(17, slot * .32):.1f}" y="{base-bar:.1f}" width="{min(34, slot * .64):.1f}" height="{bar:.1f}" rx="2" fill="#07BAB9"/>')
        text(f"{center:.1f}", f"{base-bar-6:.1f}", f"{value:,}", 10, primary, 600, "middle", width=slot-4)
        text(f"{center:.1f}", base+15, year, 10, muted, 400, "middle")
    footer_y = height - 26
    text(28, footer_y-16, "Totals follow GitHub contribution rules; inaccessible activity may be anonymized or excluded.", 11)
    text(28, footer_y, "Updated " + now.strftime("%Y-%m-%d %H:%M UTC"), 11)
    if data["restricted"]:
        text(932, footer_y, f'{data["restricted"]:,} restricted contributions reported / 365D', 10, muted, 400, "end")
    parts.append("</g></svg>")
    return "\n".join(parts) + "\n"


def read_config():
    """Validate public configuration before rendering; secrets never belong here."""
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    profile = config["profile"]
    limits = {"name": 40, "title": 70, "eyebrow": 60, "tagline": 85, "specialties": 90}
    if set(config) != {"profile", "stack", "include_private"} or set(profile) != set(limits):
        raise ValueError("Invalid configuration keys.")
    if type(config["include_private"]) is not bool:
        raise ValueError("include_private must be boolean.")
    def check(value, limit):
        if not isinstance(value, str) or len(value) > limit or any(
            ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF or c in "\ufffe\uffff" for c in value
        ):
            raise ValueError("Invalid display text.")
    for key, limit in limits.items():
        check(profile[key], limit)
    if len(config["stack"]) != 3:
        raise ValueError("Exactly three stack groups are required.")
    for group in config["stack"]:
        if set(group) != {"label", "line1", "line2"}:
            raise ValueError("Invalid stack group.")
        for key, limit in (("label", 32), ("line1", 32), ("line2", 32)):
            check(group[key], limit)
    return config


def render_static(config, theme):
    """Reuse the original Infinitum Form geometry and color palette."""
    values = {key.upper(): value for key, value in config["profile"].items()}
    for i, group in enumerate(config["stack"], 1):
        values.update({f"GROUP{i}": group["label"], f"LINE{i}A": group["line1"], f"LINE{i}B": group["line2"]})
    result = {}
    for name in ("banner", "stack"):
        source = (ROOT / "templates" / f"{name}-{theme}.svg").read_text(encoding="utf-8")
        def fit_line(match):
            tag, key, bare_key = match.groups()
            if tag is None:
                return escape(values[bare_key])
            if name == "banner":
                x = int(re.search(r' x="(\d+)"', tag)[1])
                size = int(re.search(r' font-size="(\d+)"', tag)[1])
                spacing = re.search(r' letter-spacing="([^"]+)"', tag)
                fit = fit_text(values[key], 916 - x, size, float(spacing[1]) if spacing else 0)
            else:
                fit = fit_text(values[key], 270, 12 if key.startswith("GROUP") else 16)
            return f'{tag}{fit}>{escape(values[key])}</text>'

        result[f"{name}-{theme}.svg"] = re.sub(
            r'(<text [^>]+)>\{\{([A-Z0-9]+)\}\}</text>|\{\{([A-Z0-9]+)\}\}', fit_line, source
        )
    return result


def write_assets(variants):
    """Validate and stage all SVGs before any file is replaced."""
    for svg in variants.values():
        ElementTree.fromstring(svg)
    assets = ROOT / "assets"
    with TemporaryDirectory(dir=assets, prefix=".profile-studio-") as directory:
        staging = Path(directory)
        for name, svg in variants.items():
            (staging / name).write_text(svg, encoding="utf-8", newline="\n")
        for name in variants:
            (staging / name).replace(assets / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--static-only", action="store_true", help="Render banner and stack without API calls.")
    parser.add_argument("--login", default=os.environ.get("GITHUB_REPOSITORY_OWNER", ""), help="GitHub account login for local runs.")
    args = parser.parse_args()
    config = read_config()
    variants = {}
    for theme in PALETTES:
        variants.update(render_static(config, theme))
    if not args.static_only:
        login = args.login.strip()
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", login):
            raise MetricsError("A valid GitHub login is required.")
        private = config["include_private"]
        token = os.environ.get("PROFILE_METRICS_TOKEN" if private else "GITHUB_TOKEN", "").strip()
        if not token:
            raise MetricsError("Missing required token. Previous SVGs retained.")
        if private and not token.startswith("ghp_"):
            raise MetricsError("Expected a classic PAT with only read:user scope.")
        now = datetime.now(timezone.utc).replace(microsecond=0)
        data = fetch_metrics(token, now, login, private)
        variants.update({f"activity-{theme}.svg": render(data, theme, now) for theme in PALETTES})
    write_assets(variants)
    print("Profile SVGs generated successfully.")


if __name__ == "__main__":
    try:
        main()
    except MetricsError as error:
        sys.exit(str(error))
    except Exception:
        sys.exit("Profile generation failed. No updated SVGs will be committed.")
