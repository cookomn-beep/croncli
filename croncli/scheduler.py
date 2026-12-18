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


def _first_instant_at_or_after(naive: datetime, tz: tzinfo, floor_utc: datetime) -> datetime:
    """Earliest UTC instant >= floor_utc whose local wall time is >= ``naive``.

    Handles targets inside a DST gap (returns the transition instant) and
    ambiguous targets (returns the earlier of the two occurrences).
    """
    candidates = []
    for fold in (0, 1):
        u = naive.replace(tzinfo=tz, fold=fold).astimezone(timezone.utc)
        if u >= floor_utc and u.astimezone(tz).replace(tzinfo=None) >= naive:
            candidates.append(u)
    if candidates:
        return min(candidates)
    # Target is inside a gap: scan forward minute by minute (gaps are short).
    u = floor_utc
    last = LAST_MINUTE.replace(tzinfo=timezone.utc)
    for _ in range(3 * 24 * 60):  # some zones skipped a whole calendar day
        if u >= last:
            return last + ONE_MINUTE
        if u.astimezone(tz).replace(tzinfo=None) >= naive:
            return u
        u += ONE_MINUTE
    return u


def iter_runs(schedule: CronSchedule, start: datetime, tz: tzinfo):
    """Yield matching aware datetimes strictly after ``start``.

    ``start`` must be aware. Results are in ``tz``, in chronological order.
    The search walks real (UTC) minutes, so a local time that occurs twice
    (DST fall-back) is visited twice and a local time that never occurs
    (spring-forward) is never visited. The search stops SEARCH_YEARS years
    after ``start``.
    """
    start_utc = start.astimezone(timezone.utc).replace(second=0, microsecond=0)
    limit_utc = _add_years(start.astimezone(timezone.utc).replace(tzinfo=None), SEARCH_YEARS)
    limit_utc = min(limit_utc.replace(tzinfo=timezone.utc), LAST_MINUTE.replace(tzinfo=timezone.utc))

    if start_utc >= LAST_MINUTE.replace(tzinfo=timezone.utc):
        return
    t = start_utc + ONE_MINUTE
    while t <= limit_utc:
        loc = t.astimezone(tz)
        ln = loc.replace(tzinfo=None)

        if ln.month not in schedule.months:
            nxt = _next_month(ln)
            if nxt is None:
                return
            t = _first_instant_at_or_after(nxt, tz, t + ONE_MINUTE)
            continue
        if not schedule.day_matches(ln.day, ln.month, _cron_dow(ln)):
            if ln.date() == LAST_MINUTE.date():
                return
            nxt = datetime(ln.year, ln.month, ln.day) + ONE_DAY
            t = _first_instant_at_or_after(nxt, tz, t + ONE_MINUTE)
            continue
        if ln.hour not in schedule.hours:
            if ln.date() == LAST_MINUTE.date() and ln.hour == 23:
                return
            nxt = datetime(ln.year, ln.month, ln.day, ln.hour) + timedelta(hours=1)
            t = _first_instant_at_or_after(nxt, tz, t + ONE_MINUTE)
            continue
        if ln.minute not in schedule.minutes:
            if t >= LAST_MINUTE.replace(tzinfo=timezone.utc):
                return
            t = t + ONE_MINUTE
            continue

        yield t.astimezone(tz)
        if t >= LAST_MINUTE.replace(tzinfo=timezone.utc):
            return
        t = t + ONE_MINUTE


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
