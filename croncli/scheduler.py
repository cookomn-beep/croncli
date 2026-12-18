"""Next-run calculation, timezone handling and start-time parsing."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croncli.errors import NoRunFound, StartTimeError, TimezoneError
from croncli.parser import CronSchedule

SEARCH_YEARS = 8
ONE_MINUTE = timedelta(minutes=1)
ONE_DAY = timedelta(days=1)
LAST_MINUTE = datetime(9999, 12, 31, 23, 59)

_START_RE = re.compile(
    r"(?P<y>[0-9]{4})-(?P<mo>[0-9]{2})-(?P<d>[0-9]{2})"
    r"(?:[T ](?P<h>[0-9]{2}):(?P<mi>[0-9]{2})(?::(?P<s>[0-9]{2}))?"
    r"(?:\.[0-9]{1,6})?"
    r"(?P<off>Z|[+-][0-9]{2}:?[0-9]{2})?)?\Z"
)


def load_timezone(name: str | None) -> tzinfo:
    """Return a tzinfo for an IANA name. None means UTC."""
    if name is None:
        return timezone.utc
    if not isinstance(name, str) or name.strip() == "":
        raise TimezoneError("timezone name is empty")
    name = name.strip()
    if len(name) > 100 or not name.isascii():
        raise TimezoneError(f"unknown timezone {name[:40]!r}")
    if name.upper() in ("UTC", "Z", "GMT"):
        return timezone.utc
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        raise TimezoneError(
            f"unknown timezone {name!r} (use an IANA name such as Asia/Shanghai "
            "or America/New_York; if no timezones work, the tz database is missing)"
        ) from None
    except (ValueError, OSError) as exc:
        raise TimezoneError(f"invalid timezone {name!r}: {exc}") from None


def zone_label(tz: tzinfo) -> str:
    key = getattr(tz, "key", None)
    if key:
        return key
    if tz is timezone.utc or tz.utcoffset(None) == timedelta(0):
        return "UTC"
    return str(tz)


def _fixed_from_offset(off: str) -> timezone:
    if off == "Z":
        return timezone.utc
    sign = 1 if off[0] == "+" else -1
    digits = off[1:].replace(":", "")
    hh, mm = int(digits[:2]), int(digits[2:])
    if hh > 23 or mm > 59:
        raise StartTimeError(f"invalid UTC offset {off!r}")
    return timezone(sign * timedelta(hours=hh, minutes=mm))


def _is_gap(local: datetime, tz: tzinfo) -> bool:
    """True if the naive wall time does not exist in tz (spring-forward gap)."""
    aware = local.replace(tzinfo=tz, fold=0)
    back = aware.astimezone(timezone.utc).astimezone(tz)
    return back.replace(tzinfo=None) != local


def parse_start(text: str | None, tz: tzinfo) -> datetime:
    """Parse the start time into an aware datetime expressed in ``tz``.

    Accepted: ``YYYY-MM-DD HH:MM``, ``YYYY-MM-DDTHH:MM``, optional ``:SS`` and
    fractional seconds, optional offset ``Z`` or ``+HH:MM`` / ``-HHMM``, or a
    bare date (midnight). ``None`` or ``now`` means the current time.

    A naive start is wall-clock time in ``tz``. If it falls in a DST gap it is
    an error. If it is ambiguous (fall-back), the earlier occurrence is used.
    A start with an offset is an absolute instant, converted into ``tz``.
    """
    if text is None or text.strip().lower() == "now":
        return datetime.now(timezone.utc).astimezone(tz)
    raw = text.strip()
    if len(raw) > 64:
        raise StartTimeError("start time is too long")
    m = _START_RE.match(raw)
    if not m:
        raise StartTimeError(
            f"cannot parse start time {raw!r}; use 'YYYY-MM-DD HH:MM' "
            "optionally followed by an offset such as +08:00"
        )
    try:
        naive = datetime(
            int(m["y"]), int(m["mo"]), int(m["d"]),
            int(m["h"] or 0), int(m["mi"] or 0), int(m["s"] or 0),
        )
    except ValueError as exc:
        raise StartTimeError(f"invalid start time {raw!r}: {exc}") from None
    if m["off"]:
        fixed = _fixed_from_offset(m["off"])
        return naive.replace(tzinfo=fixed).astimezone(tz)
    if _is_gap(naive, tz):
        raise StartTimeError(
            f"start time {raw!r} does not exist in {zone_label(tz)} "
            "(clocks moved forward over it)"
        )
    return naive.replace(tzinfo=tz, fold=0)


def _cron_dow(d: datetime) -> int:
    # Python: Monday=0..Sunday=6. Cron: Sunday=0..Saturday=6.
    return (d.weekday() + 1) % 7


def _add_years(d: datetime, years: int) -> datetime:
    if d.year + years > 9999:
        return datetime.max.replace(second=0, microsecond=0)
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # Feb 29
        return d.replace(year=d.year + years, day=28)


def _next_month(d: datetime) -> datetime | None:
    if d.month == 12:
        if d.year == 9999:
            return None
        return datetime(d.year + 1, 1, 1)
    return datetime(d.year, d.month + 1, 1)


def iter_runs(schedule: CronSchedule, start: datetime, tz: tzinfo):
    """Yield matching aware datetimes strictly after ``start``.

    ``start`` must be aware. Results are in ``tz``. The search stops after
    SEARCH_YEARS years past ``start`` (the generator ends).
    """
    start_utc = start.astimezone(timezone.utc)
    local_start = start.astimezone(tz).replace(tzinfo=None)
    limit_naive = _add_years(local_start, SEARCH_YEARS)
    limit_utc = min(
        _add_years(start_utc.replace(tzinfo=None), SEARCH_YEARS).replace(tzinfo=timezone.utc),
        datetime(9999, 12, 31, 23, 59, tzinfo=timezone.utc),
    )

    # First candidate: the next whole minute strictly after start, in local time.
    base = local_start.replace(second=0, microsecond=0)
    if base >= LAST_MINUTE:
        return
    cand = base + ONE_MINUTE

    while True:
        if cand > limit_naive:
            return
        if cand.month not in schedule.months:
            nxt = _next_month(cand)
            if nxt is None:
                return
            cand = nxt
            continue
        if not schedule.day_matches(cand.day, cand.month, _cron_dow(cand)):
            if cand.year == 9999 and cand.month == 12 and cand.day == 31:
                return
            cand = datetime(cand.year, cand.month, cand.day) + ONE_DAY
            continue
        if cand.hour not in schedule.hours:
            if cand.year == 9999 and cand.month == 12 and cand.day == 31 and cand.hour == 23:
                return
            cand = datetime(cand.year, cand.month, cand.day, cand.hour) + timedelta(hours=1)
            continue
        if cand.minute not in schedule.minutes:
            if cand >= LAST_MINUTE:
                return
            cand = cand + ONE_MINUTE
            continue

        # cand matches the calendar fields. Resolve it to an instant.
        aware0 = cand.replace(tzinfo=tz, fold=0)
        utc0 = aware0.astimezone(timezone.utc)
        back = utc0.astimezone(tz)
        if back.replace(tzinfo=None) != cand:
            # Nonexistent local time (spring-forward gap): skipped.
            if cand >= LAST_MINUTE:
                return
            cand = cand + ONE_MINUTE
            continue
        aware1 = cand.replace(tzinfo=tz, fold=1)
        utc1 = aware1.astimezone(timezone.utc)
        if utc1 != utc0 and aware1.astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None) == cand:
            # Ambiguous local time (fall-back): runs at both occurrences.
            instants = [utc0, utc1]
        else:
            instants = [utc0]

        for inst in instants:
            if inst > start_utc and inst <= limit_utc:
                yield inst.astimezone(tz)
        if cand >= LAST_MINUTE:
            return
        cand = cand + ONE_MINUTE


def next_runs(schedule: CronSchedule, start: datetime, tz: tzinfo, count: int) -> list:
    """Return up to ``count`` next runs. Raises NoRunFound if none exist."""
    runs = []
    for run in iter_runs(schedule, start, tz):
        runs.append(run)
        if len(runs) >= count:
            break
    if not runs:
        raise NoRunFound(
            f"no run found within {SEARCH_YEARS} years after the start time "
            f"for {schedule.expanded!r}"
        )
    return runs
