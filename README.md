# GitHub Profile Studio

**Your profile. Your data. Your infrastructure.**

Turn your GitHub profile README into a professional, automatically updated engineering dashboard. GitHub Profile Studio generates personalized banners, contribution statistics, historical charts and technology stack cards in a consistent visual style, with native light and dark theme support.

No external hosting, no tracking or telemetry, and no third-party Python dependencies. Your graphics are generated in your own repository and your credentials remain under your control.

[Live profile example](https://github.com/InfinitumForm) | [Quick start](#quick-start) | [Private contributions](#private-contributions-optional) | [Configuration](#configuration) | [Security](SECURITY.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/banner-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="./assets/banner-light.svg">
  <img src="./assets/banner-light.svg" alt="Customizable GitHub Profile Studio banner" width="100%">
</picture>

## What your profile can look like

[![InfinitumForm GitHub profile with a personalized banner and contribution dashboard](./docs/profile-example.webp)](https://github.com/InfinitumForm)

*Real profile example captured on December 9, 2026, from the original implementation. The reusable version retains the same design language and uses a more compact annual chart. The displayed figures belong to the example account; new installations start with pending activity graphics until their first successful API run.*

## Features

- Personalized SVG banner and technology stack card, configured through one JSON file.
- GitHub contribution history from account creation, a rolling 365-day activity calendar and a year-by-year bar chart.
- Public activity and optional private contribution aggregates, subject to GitHub visibility and access rules.
- Automatic light and dark graphics using GitHub README picture elements.
- Scheduled updates through GitHub Actions, approximately every six hours, with manual refresh available.
- No separate server, database, external image service, telemetry or Python package installation.
- Validated SVG output and fail-closed API handling: unsuccessful data retrieval does not publish replacement metrics.

## Quick start

### 1. Prepare your profile repository

Create or open a **public personal repository** with exactly the same name as your GitHub username (`USERNAME/USERNAME`). A root `README.md` is required for GitHub to display it on your profile. See [GitHub's profile README documentation](https://docs.github.com/en/account-and-profile/how-tos/profile-customization/managing-your-profile-readme).

### 2. Copy the project files

[Download the project ZIP](https://github.com/InfinitumForm/github-profile-studio/archive/refs/heads/main.zip) and extract it outside your profile repository. Copy the following paths into your profile repository:

```text
assets/
templates/
scripts/
tests/
config.json
.github/workflows/profile-metrics.yml
```

Copy `.github/workflows/tests.yml` if you also want standalone CI. Retain the project's [MIT copyright and permission notice](LICENSE) with the copied files; if your repository already has a license, keep the notice in a separate file.

Merge the directories carefully and review filename collisions. Do not overwrite unrelated files, your existing README or existing workflows. Do not copy the project documentation or example screenshot into your profile unless you want them there.

### 3. Configure your profile

Edit `config.json` with your name, title, tagline and technology stack. Leave `include_private` set to `false` for the default repository-token mode. See [Configuration](#configuration) below.

### 4. Add the graphics to your README

Copy the sections you want from [PROFILE.md](PROFILE.md) into your profile repository's root `README.md`. If you are starting with an empty profile, you can use that file as your README instead. Keep the relative `./assets/` paths so both themes resolve correctly.

### 5. Generate the graphics

Commit and push the files to your profile repository's default branch. Enable GitHub Actions if necessary. In your profile repository, open **Actions > Update profile metrics > Run workflow**, choose the default branch and run it.

The workflow tests the generator, queries GitHub, generates the six SVG assets and commits the updated graphics. Repository policies must allow the workflow's `GITHUB_TOKEN` to write its SVG commit to the default branch. The supplied workflow requests the necessary repository-content permission; do not grant unrelated permissions.

After a successful run, reload your profile. If you still see an old image, inspect `assets/activity-light.svg` or `assets/activity-dark.svg` on your default branch first. GitHub or browser image caching may delay the visible update.

The initial activity graphics intentionally show a pending state. Scheduled updates run approximately every six hours on the default branch of the public personal profile repository. GitHub may delay scheduled runs or disable them after 60 days of repository inactivity. See the [schedule documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).

## Configuration

All display settings are in [config.json](config.json). No Python editing is necessary for typical profile customization.

```json
{
  "profile": {
    "name": "Your Name",
    "title": "Software Engineer & Architect",
    "eyebrow": "SOFTWARE ENGINEERING",
    "tagline": "Reliable software. Thoughtful architecture. Long-term value.",
    "specialties": "APPLICATIONS  /  APIs  /  DATABASES  /  INFRASTRUCTURE"
  },
  "stack": [
    {"label": "APPLICATIONS", "line1": "PHP / JavaScript / Python", "line2": ""},
    {"label": "DATA & INTEGRATIONS", "line1": "MySQL / Redis", "line2": "REST APIs"},
    {"label": "INFRASTRUCTURE", "line1": "Linux / Docker / Nginx", "line2": "Git"}
  ],
  "include_private": false
}
```

Exactly three stack groups are required. Each group has a label and two lines; use an empty string for an unused line. The generator validates display text lengths: name 40, title 70, eyebrow 60, tagline 85, specialties 90, and each stack field 32 characters. The default Infinitum Form palette (#07BAB9 and #203B4E) is fixed in v1.0.0; the text content is configurable.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/stack-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="./assets/stack-light.svg">
  <img src="./assets/stack-light.svg" alt="Example technology and infrastructure card" width="100%">
</picture>

## Private contributions (optional)

The default mode uses the built-in repository token. To include private contributions GitHub makes available to your account:

1. Create a [classic personal access token](https://github.com/settings/tokens/new) with **only `read:user`** selected and a short expiration. Do not grant `repo` or `workflow` scopes.
2. In your profile repository, open **Settings > Secrets and variables > Actions > New repository secret**.
3. Name the secret `PROFILE_METRICS_TOKEN` and paste the token into the secret value. Never paste it into JSON, Python, Markdown or workflow source files.
4. Set `include_private` to `true` in `config.json`, commit the change to your default branch and run the workflow again.

The token must belong to the profile owner. The generator requires GitHub to confirm the exact `read:user` scope. A missing, invalid, or unverifiable private token stops generation rather than silently falling back to incomplete statistics.

The PAT is used for GraphQL queries in private mode. The temporary repository `GITHUB_TOKEN` is used for default-mode queries and for pushing generated SVGs in both modes. No private repository source access is required by this design. Revoke unused tokens and keep credentials in Actions secrets or your local environment.

## Available metrics

| Metric | What it measures |
| --- | --- |
| Lifetime contributions | Sum of available GitHub calendar totals from account creation |
| Contributions / 365 days | Total contributions recorded in the rolling window |
| Commit contributions / 365 days | GitHub-recorded commit contributions, not raw Git commit counts |
| Active days / 365 days | Days with at least one recorded contribution |
| Pull requests / 365 days | Recorded pull request contributions |
| PR reviews / 365 days | Recorded pull request review contributions |
| Public repositories | Visible public repositories owned by the account |
| GitHub member since | Account creation year |
| Contribution calendar | Daily activity levels across 365 UTC calendar dates |
| Contributions by calendar year | Available activity grouped by UTC calendar year |
| Restricted contributions | Informational count reported by GitHub, when nonzero |

The 365-day window includes the current partial UTC day. The current calendar year is counted through the run time. Restricted contributions are not added separately to the calendar total, avoiding double counting.

GitHub's contribution rules, profile settings, token access and organization policies determine the available data. Default mode may include anonymized restricted activity when the profile owner shares it. Private mode does not guarantee access to every commit or contribution ever made, and work on other platforms is not included. See the [GitHub GraphQL user reference](https://docs.github.com/en/graphql/reference/users).

## Privacy and security

There is no telemetry and no project-operated analytics endpoint. The generator requests profile identity and aggregate contribution data from GitHub's API; it does not request private repository names, source code or commit messages for its output. SVG files contain aggregate numbers, dates and configured display text.

Public graphics and their Git history can reveal activity patterns. Keep secrets out of public files, review generator and workflow changes before merging, and use GitHub-hosted runners rather than a personal workstation. See [SECURITY.md](SECURITY.md) for details and vulnerability reporting.

## Local use and testing

Python 3.10+ and the standard library are sufficient. Generate only the banner and stack without credentials or network requests:

```bash
python scripts/update_metrics.py --static-only
```

For live metrics, set `GITHUB_TOKEN` in your environment for default mode or `PROFILE_METRICS_TOKEN` for private mode, matching `include_private` in your configuration. Keep secrets out of shell history. Then run:

```bash
python scripts/update_metrics.py --login YOUR_USERNAME
```

Run the offline test suite:

```bash
python -m unittest discover -s tests -v
```

The generator validates all SVGs before replacement. An API error or incomplete calendar stops the workflow before it commits new graphics. If the push fails, inspect the Actions log for repository policies or intervening commits on the default branch, resolve the cause and rerun.

## Project structure

```text
.github/workflows/   Automation and CI
assets/              Generated light and dark SVGs
scripts/             Python generator
templates/           Banner and stack SVG templates
tests/               Offline test suite
config.json          Profile configuration
PROFILE.md           Copy-ready profile README sections
```

## Contributing and release status

Bug reports and focused pull requests are welcome. Keep the standard-library-only architecture, Infinitum Form visual identity and least-privilege security model intact. Never include credentials or private repository data in issues or tests.

The v1.0.0 release candidate has 20 passing offline tests with synthetic API fixtures. Live verification of the reusable workflow, including default-mode authentication, the classic token scope response and scheduled runs, is still required. See [RELEASE.md](RELEASE.md) and [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE). Designed in the Infinitum Form visual style.
