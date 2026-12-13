import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from scripts import update_metrics as metrics


class MetricsTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
        self.day = self.now.date()
        self.start = self.day - timedelta(days=364)
        self.config = {
            "profile": {"name": "Example", "title": "Engineer", "eyebrow": "ENGINEERING",
                        "tagline": "Example tagline", "specialties": "Examples"},
            "stack": [{"label": "TOOLS", "line1": "Python", "line2": ""} for _ in range(3)],
            "include_private": False,
        }
        self.viewer = {
            "login": "example", "createdAt": "2014-05-01T12:00:00Z",
            "repositories": {"totalCount": 5},
            "contributionsCollection": {
                "contributionCalendar": {"totalContributions": 7, "weeks": []},
                "totalCommitContributions": 6, "totalPullRequestContributions": 1,
                "totalPullRequestReviewContributions": 0, "restrictedContributionsCount": 2,
            },
        }
        self.fill_calendar()

    def fill_calendar(self, first=None):
        last = self.now.date()
        first = first or last - timedelta(days=364)
        self.viewer["contributionsCollection"]["contributionCalendar"]["weeks"] = [
            {"contributionDays": [
                {"date": (first + timedelta(days=offset)).isoformat(),
                 "contributionCount": 7 if first + timedelta(days=offset) == last else 0,
                 "contributionLevel": "SECOND_QUARTILE" if first + timedelta(days=offset) == last else "NONE"}
                for offset in range((last - first).days + 1)
            ]}
        ]

    def get_data(self, private=True, history_count=None):
        calls = []
        def fake(token, query, start, end, login, private):
            calls.append((start, end))
            if query == metrics.PROFILE_QUERY:
                return self.viewer
            amount = history_count(start, end) if history_count else (7 if end.date() == self.now.date() else 3)
            return {"contributionsCollection": {"contributionCalendar": {"totalContributions": amount}}}
        with patch.object(metrics, "graphql", side_effect=fake):
            data = metrics.fetch_metrics("test", self.now, "example", private)
        return data, calls

    def test_history_and_metrics(self):
        data, calls = self.get_data()
        self.assertEqual(data["annual"], 7)
        self.assertEqual(data["active_days"], 1)
        self.assertEqual(sum(data["years"].values()), 52)
        self.assertEqual(calls[0], (metrics.midnight(self.start), self.now))
        self.assertEqual(calls[1][0], datetime(2014, 5, 1, 12, tzinfo=timezone.utc))
        self.assertEqual(calls[-1][1], self.now)
        for previous, current in zip(calls[1:], calls[2:]):
            self.assertEqual(previous[1] + timedelta(seconds=1), current[0])

    def test_leap_year_boundaries_and_historical_aggregation(self):
        self.now = datetime(2025, 1, 1, tzinfo=timezone.utc)
        self.viewer["createdAt"] = "2023-12-31T23:59:59Z"
        self.fill_calendar()
        data, calls = self.get_data(history_count=lambda start, end: 7 if start.year == 2025 else 1)
        self.assertEqual(calls[0][0], datetime(2024, 1, 3, tzinfo=timezone.utc))
        self.assertEqual(calls[1][0], datetime(2023, 12, 31, 23, 59, 59, tzinfo=timezone.utc))
        self.assertEqual(calls[2], (datetime(2024, 1, 1, tzinfo=timezone.utc),
                                    datetime(2024, 12, 30, 23, 59, 59, tzinfo=timezone.utc)))
        self.assertEqual(calls[3], (datetime(2024, 12, 31, tzinfo=timezone.utc),
                                    datetime(2024, 12, 31, 23, 59, 59, tzinfo=timezone.utc)))
        self.assertEqual(calls[4], (self.now, self.now))
        self.assertEqual(data["years"], {2023: 1, 2024: 2, 2025: 7})
        self.assertIn(datetime(2024, 2, 29).date(), data["days"])

    def test_new_account_uses_creation_instant_for_history(self):
        self.viewer["createdAt"] = "2026-12-10T13:00:00+01:00"
        self.fill_calendar(first=self.day)
        data, calls = self.get_data()
        self.assertEqual(calls[1:], [(self.now, self.now)])
        self.assertEqual(list(data["days"]), [self.day])

    def test_future_account_creation_rejected(self):
        self.viewer["createdAt"] = "2026-12-10T12:00:01Z"
        with self.assertRaisesRegex(metrics.MetricsError, "creation timestamp"):
            self.get_data()

    def test_early_account_is_supported(self):
        self.viewer["createdAt"] = "2007-10-20T05:24:19Z"
        data, _ = self.get_data()
        self.assertEqual(data["created_year"], 2007)

    def test_both_themes(self):
        data, _ = self.get_data()
        for theme in metrics.PALETTES:
            svg = metrics.render(data, theme, self.now)
            root = ElementTree.fromstring(svg)
            self.assertEqual(root.attrib["width"], "960")
            self.assertIn(">52</text>", svg)
            self.assertIn("2026", svg)
            self.assertIn("#07BAB9", svg)
            self.assertNotIn("example", svg)

    def test_public_label(self):
        data, _ = self.get_data(False)
        svg = metrics.render(data, "light", self.now)
        self.assertIn("Activity visible to the workflow token", svg)
        self.assertIn("2 restricted contributions reported / 365D", svg)
        self.assertEqual(data["annual"], 7)

    def test_dense_chart_labels_fit_year_slots(self):
        data, _ = self.get_data(False)
        data["years"] = dict.fromkeys(range(2007, 2027), 2_147_483_647)
        for theme in metrics.PALETTES:
            svg = ElementTree.fromstring(metrics.render(data, theme, self.now))
            labels = [item for item in svg.findall(".//{*}text") if item.text == "2,147,483,647"]
            self.assertEqual(len(labels), 20)
            for label in labels:
                self.assertLess(float(label.attrib["textLength"]), 904 / 20)

    def test_inconsistent_calendar_rejected(self):
        self.viewer["contributionsCollection"]["contributionCalendar"]["totalContributions"] = 8
        with self.assertRaisesRegex(metrics.MetricsError, "Calendar totals disagree"):
            self.get_data()

    def test_missing_zero_day_is_rejected(self):
        self.viewer["contributionsCollection"]["contributionCalendar"]["weeks"][0]["contributionDays"].pop(1)
        with self.assertRaisesRegex(metrics.MetricsError, "incomplete contribution calendar"):
            self.get_data()

    def test_historical_shortfall_cannot_be_hidden_by_earlier_years(self):
        with self.assertRaisesRegex(metrics.MetricsError, "Historical totals disagree"):
            self.get_data(history_count=lambda start, end: 0 if end.year == 2026 else 100)

    def test_wrong_account_rejected(self):
        self.viewer["login"] = "another-account"
        with self.assertRaises(RuntimeError):
            self.get_data()

    def test_static_escapes_xml(self):
        config = self.config
        config["profile"]["name"] = 'A <script> & {{NAME}}'
        for theme in metrics.PALETTES:
            for name, svg in metrics.render_static(config, theme).items():
                ElementTree.fromstring(svg)
                self.assertNotIn("<script>", svg)
                if name.startswith("banner"):
                    self.assertEqual(svg.count("A &lt;script&gt; &amp; {{NAME}}"), 2)

    def test_long_static_text_fits_existing_layout(self):
        config = self.config
        config["profile"]["name"] = "W" * 40
        config["profile"]["title"] = "界" * 70
        config["stack"][0]["line1"] = "W" * 32
        for theme in metrics.PALETTES:
            for name, svg in metrics.render_static(config, theme).items():
                root = ElementTree.fromstring(svg)
                fitted = [item for item in root.findall(".//{*}text") if "textLength" in item.attrib]
                self.assertEqual(len(fitted), 2 if name.startswith("banner") else 1)
                for label in fitted:
                    self.assertEqual(label.attrib["lengthAdjust"], "spacingAndGlyphs")
                    limit = 916 if name.startswith("banner") else 322
                    self.assertLess(int(label.attrib["x"]) + float(label.attrib["textLength"]), limit + 1)

    def test_validate_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "assets").mkdir()
            old = root / "assets" / "banner-light.svg"
            old.write_text("old")
            with patch.object(metrics, "ROOT", root):
                with self.assertRaises(ElementTree.ParseError):
                    metrics.write_assets({"banner-light.svg": "<svg/>", "banner-dark.svg": "<broken"})
            self.assertEqual(old.read_text(), "old")

    def test_graphql_public_and_private_request_shapes(self):
        class Response(io.BytesIO):
            headers = {}
        for private in (False, True):
            field = "viewer" if private else "user"
            response = Response(json.dumps({"data": {field: {"login": "example"}}}).encode())
            if private:
                response.headers = {"X-OAuth-Scopes": "read:user"}
            with patch.object(metrics, "build_opener") as opener:
                opener.return_value.open.return_value = response
                result = metrics.graphql("test", metrics.PROFILE_QUERY, self.now, self.now, "example", private)
                request = opener.return_value.open.call_args.args[0]
                payload = json.loads(request.data)
                self.assertEqual(result["login"], "example")
                self.assertEqual("login" in payload["variables"], not private)
                self.assertIn("viewer {" if private else "user(login: $login)", payload["query"])
                self.assertEqual(request.full_url, metrics.ENDPOINT)
                self.assertEqual(request.get_header("Authorization"), "Bearer test")
                self.assertNotIn("nodes", payload["query"])

    def test_broad_or_unverified_private_scope_rejected(self):
        class Response(io.BytesIO):
            pass
        for scope_header in ({}, {"X-OAuth-Scopes": "repo, read:user"}, {"X-OAuth-Scopes": ""}):
            with self.subTest(scope_header=scope_header), patch.object(metrics, "build_opener") as opener:
                response = Response(b'{}')
                response.headers = scope_header
                opener.return_value.open.return_value = response
                with self.assertRaisesRegex(metrics.MetricsError, "only read:user"):
                    metrics.graphql("test", metrics.PROFILE_QUERY, self.now, self.now, "example", True)

    def test_partial_graphql_response_is_rejected_without_echoing_errors(self):
        class Response(io.BytesIO):
            headers = {}

        with patch.object(metrics, "build_opener") as opener:
            payload = {"data": {"user": {"login": "example"}}, "errors": [{"message": "raw-response-marker"}]}
            opener.return_value.open.return_value = Response(json.dumps(payload).encode())
            with self.assertRaisesRegex(metrics.MetricsError, "^GitHub GraphQL returned incomplete data\\.$"):
                metrics.graphql("test", metrics.PROFILE_QUERY, self.now, self.now, "example", False)

    def test_failed_fetch_never_reaches_asset_writes(self):
        with patch.object(metrics.sys, "argv", ["update_metrics.py", "--login", "example"]), \
             patch.dict(metrics.os.environ, {"GITHUB_TOKEN": "test"}, clear=True), \
             patch.object(metrics, "read_config", return_value=self.config), \
             patch.object(metrics, "fetch_metrics", side_effect=metrics.MetricsError("incomplete")) as fetch, \
             patch.object(metrics, "write_assets") as write:
            with self.assertRaisesRegex(metrics.MetricsError, "incomplete"):
                metrics.main()
            self.assertEqual(fetch.call_args.args[0], "test")
            self.assertFalse(fetch.call_args.args[3])
            write.assert_not_called()

    def test_private_mode_uses_only_the_opt_in_token(self):
        self.config["include_private"] = True
        env = {"GITHUB_TOKEN": "repository-test", "PROFILE_METRICS_TOKEN": "ghp_test"}
        with patch.object(metrics.sys, "argv", ["update_metrics.py", "--login", "example"]), \
             patch.dict(metrics.os.environ, env, clear=True), \
             patch.object(metrics, "read_config", return_value=self.config), \
             patch.object(metrics, "fetch_metrics", side_effect=metrics.MetricsError("incomplete")) as fetch, \
             patch.object(metrics, "write_assets") as write:
            with self.assertRaisesRegex(metrics.MetricsError, "incomplete"):
                metrics.main()
            self.assertEqual(fetch.call_args.args[0], "ghp_test")
            self.assertTrue(fetch.call_args.args[3])
            write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
