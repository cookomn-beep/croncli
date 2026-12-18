# croncli: cron expression parser and next-run calculator

**Discipline: Precision**

## What it does

`croncli` reads a standard 5-field cron expression (minute, hour, day-of-month,
month, day-of-week) and prints the next run times after a given start time.
It can also describe a schedule in plain English (`--explain`) and check
whether an expression is valid (`--validate`).

It is a command-line tool written in Python 3 with the standard library only.
No installation and no dependencies.

Supported syntax:

| Feature | Examples |
| --- | --- |
| Any value | `*` |
| Single value | `5` |
| List | `1,15,30` |
| Range | `1-5`, `MON-FRI`, `JAN-MAR` |
| Steps | `*/15`, `10-30/10`, `5/15` (`5/15` means 5,20,35,50) |
| Month names | `JAN` ... `DEC`, any case |
| Day names | `SUN` ... `SAT`, any case; `7` also means Sunday |
| Shortcuts | `@yearly`, `@annually`, `@monthly`, `@weekly`, `@daily`, `@midnight`, `@hourly` (any case) |

## How to run it

Python 3.9 or newer (developed and tested on 3.13). Run from the repository root.

```
python3 -m croncli '*/15 9-17 * * MON-FRI' --from '2026-12-19 02:20' -n 5
python3 -m croncli '30 2 * * *' --from '2026-03-07 00:00' --tz America/New_York -n 3
python3 -m croncli --explain '0 0 1,15 * 5'
python3 -m croncli --validate '0 0 29 2 *' --from '2027-01-01 00:00'
python3 -m croncli --help
```

Options:

- `EXPRESSION` the cron expression, quoted so the shell does not expand `*`.
- `-f, --from START` start time. Default is the current time. See "Start time" below.
- `-n, --count N` how many run times to print, 1 to 10000. Default 1.
- `--tz ZONE` IANA timezone such as `Asia/Shanghai` or `America/New_York`. Default `UTC`.
- `--explain` print a plain-English description instead of run times.
- `--validate` check the expression. With `--from` or `--tz` it also checks that a run exists within 8 years.

Output format is one line per run: `YYYY-MM-DD HH:MM ±HHMM Zone`.
The offset makes repeated hours at the end of daylight saving time unambiguous.

Exit codes:

- `0` success
- `1` invalid input (expression, timezone, start time, count) or no run within the search window
- `2` command-line usage error (unknown option, conflicting modes)

Errors go to stderr as `croncli: error: ...`. Bad input never prints a traceback.

### Run all tests

```
python3 -m unittest discover -s tests -v
```

The suite uses `unittest` only. It covers the parser, the day-of-month /
day-of-week rule, month lengths, leap years, timezones and DST, start time and
count parsing, the CLI through subprocess, `--explain`, hostile input, and a
randomized comparison against an independent brute-force reference with a
fixed seed.

### Demo

`demo.txt` is a recorded terminal session, produced by running
`sh make_demo.sh > demo.txt`. It shows normal use, `--explain`, `--validate`,
DST transitions, leap years, and several bad inputs with their exit codes.

## Edge cases covered

Expression parsing:

- empty string, whitespace only, tabs and repeated spaces between fields
- too few fields, too many fields (6 fields with seconds, 7 with year)
- out-of-range values in every field (minute 60, hour 24, day 0 or 32, month 0 or 13, weekday 8)
- reversed ranges (`5-1`, `FRI-MON`), open ranges (`5-`, `-5`), double dashes
- step 0, negative numbers, negative steps, huge numbers and huge steps
- empty list items (`1,,2`, trailing or leading comma), missing step (`*/`)
- names in fields that do not allow them, unknown names
- non-ASCII input: fullwidth and Arabic-Indic digits, unicode symbols, emoji
- very long input (expressions over 1000 characters are rejected before parsing)
- unknown shortcuts (`@reboot`), shortcuts with extra fields
- unsupported extensions `?`, `L`, `W`, `#`, `LW`
- non-string input when used as a library

Calendar and scheduling:

- the next run is strictly after the start time, including when the start is exactly on a matching minute, and when the start has seconds
- hour, day, month and year rollovers
- the day-of-month / day-of-week rule (below), including `*/2` fields that start with `*` and full ranges like `1-31` that do not
- month lengths: the 31st skips 30-day months, February
- leap years: 2028 is a leap year, 2100 is not, 2000 was; Feb 29 schedules
- impossible dates such as Feb 30, Feb 31 or April 31: the search stops after 8 years and reports that no run was found instead of looping
- the end of the representable calendar (year 9999)
- if fewer than N runs exist inside the 8-year window, the runs that exist are printed

Timezones and DST:

- IANA zones through `zoneinfo`, including half-hour offsets (Asia/Kolkata) and 30-minute DST shifts (Australia/Lord_Howe)
- unknown timezone names, empty names, path-like names
- missing timezone database: reported as an error instead of a crash
- spring-forward gaps in both hemispheres (America/New_York, Europe/London, Australia/Sydney)
- zones where the clock jumps at midnight (America/Santiago, Asia/Beirut)
- a zone that skipped a whole calendar day (Pacific/Apia, 2011-12-30)
- fall-back repeated hours (America/New_York, Europe/London, Australia/Lord_Howe)
- a start time that falls inside a gap, or inside a repeated hour

Other CLI input:

- bad start time strings, impossible dates in the start time (2026-02-30, 2100-02-29)
- bad N: 0, negative, text, decimals, above 10000
- `--explain` together with `--validate`, unknown options

## Known limitations and unsupported syntax

- Only the classic 5-field format. Seconds and year fields are not supported.
- Extensions `?`, `L`, `W`, `LW`, `nW`, `#` are rejected.
- `@reboot` is rejected because it is not a schedule.
- Wrap-around ranges such as `FRI-MON` or `22-2` are rejected. Write them as lists (`FRI-SAT,SUN-MON`).
- Only 3-letter English month and day names.
- Nicknames are case-insensitive, but nothing else about Vixie cron extensions (like `RANDOM` in some variants) is supported.
- The search window is 8 years after the start. A schedule that first matches later than that is reported as having no run. The longest normal gap is about 8 years (Feb 29 from March 2096 to February 2104 is just under 8 years).
- If fewer than N runs exist within 8 years, only the ones found are printed, with exit code 0.
- The default timezone is UTC, not the system local time.
- Start times must be `YYYY-MM-DD`, `YYYY-MM-DD HH:MM[:SS]` or the same with `T`, optionally with `Z` or `±HH:MM`. No other date formats.
- Named fixed offsets (`UTC+8`) are not accepted as `--tz`; use an IANA name.
- `--explain` output is a best-effort description; for unusual combinations it lists values rather than finding the shortest phrase.
- Historical timezone data depends on the system's tz database.

## Main design decisions

**Day-of-month / day-of-week rule.** This follows classic Vixie cron. A day
field is "restricted" when it does not start with `*`. If both day-of-month and
day-of-week are restricted, a day matches if **either** matches. If at least one
of them starts with `*`, **both** must match. So `0 0 1,15 * 5` runs on the 1st
and 15th and on every Friday, while `0 0 1,15 * *` runs only on the 1st and
15th. `*/2` starts with `*`, so it counts as unrestricted; `1-31` does not
start with `*`, so it counts as restricted even though it includes every day.

**Next means strictly after.** Runs are at second 0 of a minute. The first
printed run is the first matching minute strictly later than the start instant.

**Search order and bound.** The search walks real (UTC) minutes but skips whole
months, days and hours that cannot match, so it stays fast. It stops 8 years
after the start.

**DST spring-forward.** A scheduled local time that does not exist is skipped.
For example `30 2 * * *` in America/New_York does not run on 2026-03-08,
because 02:30 never happened that day. It runs again on 2026-03-09.

**DST fall-back.** A scheduled local time that happens twice runs twice, once
at each occurrence, in chronological order. For example `30 1 * * *` in
America/New_York runs at 01:30 -04:00 and again at 01:30 -05:00 on 2026-11-01.
This keeps `* * * * *` producing one run per real minute through the repeated
hour, and it means the output is always ordered by real time. Other tools
choose to run only once; this is a deliberate choice, documented here.

**Start time.** A start without an offset is read as wall-clock time in `--tz`.
If that wall time is inside a gap, it is an error. If it is ambiguous, the
earlier occurrence is used. A start with an offset (`Z`, `+08:00`) is an
absolute instant and is converted into `--tz`.

**Strict parsing.** Anything outside the supported syntax is an error rather
than silently ignored, so typos do not turn into a different schedule.

**No tracebacks.** The CLI catches input errors and prints a short message.
An unexpected internal error would be reported as `internal error` with exit
code 3; the tests check that hostile input never reaches that path.

## Project layout

```
croncli/__main__.py   python3 -m croncli
croncli/cli.py        argument parsing, output, exit codes
croncli/parser.py     expression parser
croncli/scheduler.py  next-run search, timezones, start time parsing
croncli/explain.py    plain-English descriptions
croncli/errors.py     error types
tests/                unittest suite
demo.txt              recorded terminal session
make_demo.sh          regenerates demo.txt
```

## AI tools

This project was written with the assistance of an AI coding assistant
(Grok Bot) during the build window. The assistant worked from the saved
project plan and the Precision lane brief. It wrote the parser, scheduler,
CLI, tests and this README on this computer, ran the test suite after each
step, and fixed failures as they came up. Two kinds of fixes came out of that:
a bug where results around the DST fall-back hour came out in the wrong order,
which was fixed by searching in real time order; and a few test expectations
that were wrong about the calendar (for example, the second run of
`0 0 28,29 2 *` after Feb 2027 is Feb 28 2028, not Feb 29). The demo
transcript was generated by actually running the tool. No code was written
before the window opened.
