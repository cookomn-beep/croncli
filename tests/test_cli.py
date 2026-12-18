import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

from croncli.cli import main

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def call(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


def proc(*args, timeout=30):
    return subprocess.run([sys.executable, "-m", "croncli", *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=timeout)


class NextRuns(unittest.TestCase):
    def test_default_one_run(self):
        code, out, err = call("* * * * *", "--from", "2026-12-19 02:20")
        self.assertEqual(code, 0)
        self.assertEqual(out, "2026-12-19 02:21 +0000 UTC\n")
        self.assertEqual(err, "")

    def test_count(self):
        code, out, _ = call("*/15 9-17 * * MON-FRI", "--from", "2026-12-19 02:20", "-n", "3")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [
            "2026-12-21 09:00 +0000 UTC",
            "2026-12-21 09:15 +0000 UTC",
            "2026-12-21 09:30 +0000 UTC",
        ])

    def test_timezone_output(self):
        code, out, _ = call("30 2 * * *", "--from", "2026-03-07 00:00", "--tz", "America/New_York", "-n", "2")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [
            "2026-03-07 02:30 -0500 America/New_York",
            "2026-03-09 02:30 -0400 America/New_York",
        ])

    def test_default_start_is_now(self):
        code, out, _ = call("* * * * *")
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 1)


class ExplainAndValidate(unittest.TestCase):
    def test_explain(self):
        code, out, _ = call("--explain", "*/15 9-17 * * MON-FRI")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(),
                         "Every 15 minutes during 09:00 through 17:59, on Monday through Friday.")

    def test_explain_or_rule_mentioned(self):
        code, out, _ = call("--explain", "30 4 1,15 * 5")
        self.assertEqual(code, 0)
        self.assertIn("either day condition is enough", out)
        self.assertIn("1st and 15th", out)
        self.assertIn("Friday", out)

    def test_explain_shortcut(self):
        code, out, _ = call("--explain", "@weekly")
        self.assertEqual(code, 0)
        self.assertIn("Sunday", out)
        self.assertIn("@weekly means '0 0 * * 0'", out)

    def test_validate_ok(self):
        code, out, _ = call("--validate", "0 0 * * *")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "valid: 0 0 * * *")

    def test_validate_syntax_only_accepts_impossible_date(self):
        # Without a start time, --validate only checks syntax.
        code, out, _ = call("--validate", "0 0 30 2 *")
        self.assertEqual(code, 0)

    def test_validate_with_start_detects_no_run(self):
        code, out, err = call("--validate", "0 0 30 2 *", "--from", "2026-01-01 00:00")
        self.assertEqual(code, 1)
        self.assertIn("no run found", err)

    def test_validate_with_start_shows_next(self):
        code, out, _ = call("--validate", "0 0 29 2 *", "--from", "2027-01-01 00:00")
        self.assertEqual(code, 0)
        self.assertIn("next run: 2028-02-29 00:00 +0000 UTC", out)

    def test_validate_bad_expression(self):
        code, _, err = call("--validate", "61 * * * *")
        self.assertEqual(code, 1)
        self.assertIn("minute", err)


class Errors(unittest.TestCase):
    def check_error(self, *args, code=1):
        c, out, err = call(*args)
        self.assertEqual(c, code, (args, out, err))
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("croncli: error:") or err.startswith("usage:"), err)
        self.assertNotIn("Traceback", err)

    def test_no_expression(self):
        self.check_error()

    def test_empty_expression(self):
        self.check_error("")

    def test_bad_expression(self):
        self.check_error("* * *")

    def test_bad_timezone(self):
        self.check_error("--tz", "Mars/Base", "* * * * *")

    def test_bad_start(self):
        self.check_error("--from", "yesterday", "* * * * *")

    def test_bad_counts(self):
        for n in ("0", "-1", "abc", "1.5", "10001", "", "1e3", "\u0661"):
            self.check_error("-n", n, "* * * * *")

    def test_count_limit_ok(self):
        code, out, _ = call("-n", "10000", "* * * * *", "--from", "2026-01-01 00:00")
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 10000)

    def test_usage_error_exit_2(self):
        self.check_error("--explain", "--validate", "* * * * *", code=2)
        self.check_error("--no-such-flag", "* * * * *", code=2)

    def test_impossible_schedule(self):
        self.check_error("0 0 30 2 *", "--from", "2026-01-01 00:00")

    def test_start_in_dst_gap(self):
        self.check_error("--from", "2026-03-08 02:30", "--tz", "America/New_York", "* * * * *")

    def test_help_exit_0(self):
        code, out, _ = call("--help")
        self.assertEqual(code, 0)
        self.assertIn("--explain", out)


class SubprocessHostile(unittest.TestCase):
    """Run the real process so tracebacks on stderr would be visible."""

    CASES = [
        [""],
        ["   "],
        ["* * *"],
        ["* * * * * *"],
        ["60 * * * *"],
        ["5-1 * * * *"],
        ["*/0 * * * *"],
        ["-1 * * * *"],
        ["9" * 30 + " * * * *"],
        ["\uff11 * * * *"],
        ["\U0001F4A5 * * * *"],
        ["* " * 5000],
        ["@reboot"],
        ["* * * * ?", ],
        ["0 0 30 2 *", "--from", "2026-01-01"],
        ["* * * * *", "--tz", "Mars/Base"],
        ["* * * * *", "--tz", ""],
        ["* * * * *", "--from", "not a date"],
        ["* * * * *", "--from", "2026-02-30 00:00"],
        ["* * * * *", "-n", "zero"],
        ["* * * * *", "-n", "-5"],
        ["--explain", ""],
        ["--validate", "a b c d e"],
        ["* * * * *", "--from", "9999-12-31 23:59"],
    ]

    def test_hostile_inputs_never_traceback(self):
        for args in self.CASES:
            with self.subTest(args=args[:2]):
                p = proc(*args)
                self.assertNotEqual(p.returncode, 0, args[:2])
                self.assertNotIn("Traceback", p.stderr, args[:2])
                self.assertEqual(p.stdout, "", args[:2])
                self.assertIn("error", p.stderr, args[:2])

    def test_success_via_subprocess(self):
        p = proc("0 0 1 1 *", "--from", "2026-12-19 02:20", "-n", "2")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.splitlines(),
                         ["2027-01-01 00:00 +0000 UTC", "2028-01-01 00:00 +0000 UTC"])


if __name__ == "__main__":
    unittest.main()
