"""Command line interface.

Exit codes:
  0  success
  1  invalid input (bad expression, timezone, start time or count), or no run
     exists within the search window
  2  command-line usage error (argparse)
"""

from __future__ import annotations

import argparse
import sys

from croncli import __version__
from croncli.errors import CronError
from croncli.explain import explain
from croncli.parser import parse
from croncli.scheduler import load_timezone, next_runs, parse_start, zone_label

MAX_COUNT = 10000


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write(f"croncli: error: {message}\n")
        raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(
        prog="croncli",
        description="Parse a 5-field cron expression and print the next run times.",
        epilog=(
            "examples:\n"
            "  python3 -m croncli '*/15 9-17 * * MON-FRI' --from '2026-12-19 02:20' -n 3\n"
            "  python3 -m croncli '30 2 * * *' --from '2026-03-07 00:00' --tz America/New_York\n"
            "  python3 -m croncli --explain '0 0 1,15 * 5'\n"
            "  python3 -m croncli --validate '0 0 30 2 *'\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("expression", nargs="?", help="cron expression, quote it")
    p.add_argument("-f", "--from", dest="start", default=None,
                   help="start time 'YYYY-MM-DD HH:MM[:SS]' (default: now). "
                        "Runs strictly after this time are printed.")
    p.add_argument("-n", "--count", default="1",
                   help="how many run times to print, 1-%d (default: 1)" % MAX_COUNT)
    p.add_argument("--tz", default=None,
                   help="IANA timezone, e.g. Asia/Shanghai (default: UTC)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--explain", action="store_true",
                      help="describe the schedule in plain English")
    mode.add_argument("--validate", action="store_true",
                      help="check the expression; with --from/--tz also check that a run exists")
    p.add_argument("--version", action="version", version=f"croncli {__version__}")
    return p


def parse_count(text: str) -> int:
    t = text.strip()
    if not t.isascii() or not t.isdigit() or len(t) > 9:
        raise CronError(f"invalid count {text!r}: expected a whole number from 1 to {MAX_COUNT}")
    n = int(t)
    if n < 1 or n > MAX_COUNT:
        raise CronError(f"count {n} is out of range 1-{MAX_COUNT}")
    return n


def format_run(dt) -> str:
    return f"{dt:%Y-%m-%d %H:%M} {dt:%z} {zone_label(dt.tzinfo)}"


def run(args) -> int:
    if args.expression is None:
        raise CronError("no cron expression given (try --help)")
    schedule = parse(args.expression)

    if args.explain:
        print(explain(schedule))
        if schedule.source.strip() != schedule.expanded and schedule.source.strip().startswith("@"):
            print(f"({schedule.source.strip()} means '{schedule.expanded}')")
        return 0

    if args.validate:
        tz = load_timezone(args.tz)
        if args.start is not None or args.tz is not None:
            start = parse_start(args.start, tz)
            runs = next_runs(schedule, start, tz, 1)
            print(f"valid: {schedule.expanded}")
            print(f"next run: {format_run(runs[0])}")
        else:
            print(f"valid: {schedule.expanded}")
        return 0

    count = parse_count(args.count)
    tz = load_timezone(args.tz)
    start = parse_start(args.start, tz)
    for dt in next_runs(schedule, start, tz, count):
        print(format_run(dt))
    return 0


def main(argv=None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    try:
        return run(args)
    except CronError as exc:
        sys.stderr.write(f"croncli: error: {exc}\n")
        return 1
    except BrokenPipeError:
        return 1
    except Exception as exc:  # last-resort guard: never show a traceback to the user
        sys.stderr.write(f"croncli: internal error: {type(exc).__name__}: {exc}\n")
        return 3
