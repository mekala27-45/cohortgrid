"""The offline report, CLI and JSON should tell the same story."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cohortgrid.cli import main
from scripts.build_demo import CHANGES, render_changes


DATES = ["--before", "2026-02-01", "--after", "2026-02-12"]


class ComparisonCommandTests(unittest.TestCase):
    def render(self, *args):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(main(["compare", *args]), 0)
        return stdout.getvalue()

    def test_published_html_matches_the_demo(self):
        page = self.render("--demo", *DATES, "--format", "html")
        self.assertEqual(page, render_changes())
        self.assertEqual(page, CHANGES.read_text(encoding="utf-8"))
        for token in ("<script", "src=", "href=", "url(", "@import"):
            self.assertNotIn(token, page.lower())
        markdown = self.render("--demo", *DATES)
        for output in (markdown, page):
            for value in ("71 / 94", "87 / 112", "+2.15 pp", "+16 returning, +18 eligible",
                          "16 / 18", "2026-01-26", "Newly complete",
                          "-4.01 pp", "No comparison"):
                self.assertIn(value, output)

    def test_same_source_in_csv_and_json_without_user_or_segment_names(self):
        rows = [
            {"user_id": "private-user", "date": day, "segment": "private-segment"}
            for day in ("2026-01-31", "2026-02-01", "2026-02-01", "2026-03-01")
        ]
        args = ["--grain", "monthly", "--before", "2026-01-31", "--after", "2026-02-28"]
        with tempfile.TemporaryDirectory() as temp:
            csv = Path(temp) / "source.csv"
            document = Path(temp) / "source.json"
            csv.write_text("user_id,date,segment\n" + "".join(
                "{user_id},{date},{segment}\n".format(**r) for r in rows
            ), encoding="utf-8")
            document.write_text(json.dumps({"events": rows}), encoding="utf-8")
            for fmt in ("markdown", "html", "json"):
                text = self.render(str(csv), *args, "--format", fmt)
                self.assertEqual(text, self.render(str(document), *args, "--format", fmt))
                self.assertNotIn("private-", text)
                if fmt == "json":
                    periods = json.loads(text)["periods"]
                    self.assertEqual(len(periods), 2)
                    self.assertIsNone(periods[1]["before"]["rate"])
                    self.assertEqual(periods[1]["after"]["retained"], 1)
                    self.assertIsNone(periods[1]["change_pp"])

    def test_offsetting_effects_show_up_in_both_readable_formats(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "history.csv"
            path.write_text("user_id,date\na,2026-01-05\na,2026-01-12\nb,2026-01-05\n"
                            "c,2026-01-12\nc,2026-01-19\nd,2026-01-19\n", encoding="utf-8")
            for fmt in ("markdown", "html"):
                report = self.render(str(path), "--before", "2026-01-18", "--after", "2026-02-01",
                                     "--format", fmt)
                for value in ("+12.50 pp", "-12.50 pp", "0 / 1", "1 / 1", "Not eligible"):
                    self.assertIn(value, report)

    def test_no_completed_periods(self):
        args = ["--demo", "--before", "2026-01-03", "--after", "2026-01-05"]
        for fmt in ("markdown", "html"):
            self.assertIn("No completed periods", self.render(*args, "--format", fmt))
        self.assertEqual(json.loads(self.render(*args, "--format", "json"))["periods"], [])

    def test_lookback_uses_calendar_days_even_for_monthly_cohorts(self):
        for grain, before, after, days in (
            ("weekly", "2026-02-01", "2026-02-12", "11"),
            ("monthly", "2024-02-29", "2024-03-01", "1"),
            ("weekly", "2025-12-31", "2026-01-07", "7"),
        ):
            args = ["--demo", "--grain", grain, "--after", after, "--format", "json"]
            with self.subTest(after=after):
                report = self.render(*args, "--lookback-days", days)
                self.assertEqual(report, self.render(*args, "--before", before))
                self.assertEqual(json.loads(report)["before"], before)

    def test_invalid_lookbacks_fail_before_opening_history(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "runs.db"
            args = ["compare", "--demo", "--after", "2026-02-12", "--store", str(path)]
            for extra in ([], ["--lookback-days", "0"], ["--lookback-days", "-1"],
                          ["--lookback-days", "1.5"], ["--lookback-days", "999999999999"],
                          ["--lookback-days", "7", "--before", "2026-02-05"]):
                out, err = io.StringIO(), io.StringIO()
                with self.subTest(extra=extra), redirect_stdout(out), redirect_stderr(err):
                    with self.assertRaises(SystemExit) as exc:
                        main(args + extra)
                    self.assertEqual(exc.exception.code, 2)
                    self.assertEqual(out.getvalue(), "")
                    self.assertNotIn("run_hash=", err.getvalue())
                    self.assertFalse(path.exists())

    def test_demo_cannot_count_unobserved_weeks_as_zero(self):
        for end in ("2026-02-13", "2026-05-31"):
            with self.subTest(end=end):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as exc:
                    main(["compare", "--demo", "--before", "2026-02-12", "--after", end])
                self.assertEqual(exc.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("2026-02-12", err.getvalue())

    def test_invalid_input_fails_before_emitting_a_report(self):
        cases = [
            DATES, ["--demo", "sample.csv", *DATES], ["missing.csv", *DATES],
            ["--demo", "--before", "2026-01-32", "--after", "2026-02-01"],
            ["--demo", "--before", "2026-02-02", "--after", "2026-02-01"],
            ["--demo", "--before", "2026-02-01", "--after", "2026-02-01"],
        ]
        for args in cases:
            with self.subTest(args=args):
                stdout, stderr = io.StringIO(), io.StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as e:
                    main(["compare", *args])
                self.assertEqual(e.exception.code, 2)
                self.assertEqual(stdout.getvalue(), "")
                self.assertNotIn("Traceback", stderr.getvalue())
