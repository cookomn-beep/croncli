"""Plain-English descriptions of parsed cron schedules."""

from __future__ import annotations

from croncli.parser import CronSchedule

MONTH_LABELS = ["", "January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December"]
DOW_LABELS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def _runs(values, low, high):
    """Group sorted values into consecutive runs [(a, b), ...]."""
    vals = sorted(values)
    out = []
    for v in vals:
        if out and v == out[-1][1] + 1:
            out[-1][1] = v
        else:
            out.append([v, v])
    return [tuple(r) for r in out]


def _join(items):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _uniform_step(values, low, high):
    """If values are low, low+k, ... covering the field, return k, else None."""
    vals = sorted(values)
    if len(vals) < 3 or vals[0] != low:
        return None
    k = vals[1] - vals[0]
    if k < 2:
        return None
    if vals != list(range(low, high + 1, k)):
        return None
    return k


def _ordinal(n):
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _time_phrase(s: CronSchedule) -> str:
    minutes, hours = s.minutes, s.hours
    all_m = len(minutes) == 60
    all_h = len(hours) == 24
    mstep = _uniform_step(minutes, 0, 59)
    hstep = _uniform_step(hours, 0, 23)

    if all_m and all_h:
        return "every minute"
    if all_m:
        return "every minute during " + _hours_phrase(hours, hstep)
    if all_h:
        if mstep:
            return f"every {mstep} minutes"
        if len(minutes) == 1:
            m = next(iter(minutes))
            return "every hour on the hour" if m == 0 else f"every hour at {m} minutes past the hour"
        return "every hour at minutes " + _join(f"{m:02d}" for m in sorted(minutes))
    if len(minutes) == 1 and not (hstep and len(hours) > 1):
        m = next(iter(minutes))
        if len(hours) == 1:
            h = next(iter(hours))
            return f"at {h:02d}:{m:02d}"
        return f"at {m:02d} minutes past " + _join(f"{h:02d}:00" for h in sorted(hours))
    if mstep and len(hours) >= 1:
        return f"every {mstep} minutes during " + _hours_phrase(hours, hstep)
    times = [f"{h:02d}:{m:02d}" for h in sorted(hours) for m in sorted(minutes)]
    if len(times) <= 12:
        return "at " + _join(times)
    return ("at minutes " + _join(f"{m:02d}" for m in sorted(minutes))
            + " past " + _join(f"{h:02d}:00" for h in sorted(hours)))


def _hours_phrase(hours, hstep):
    if hstep:
        return f"every {hstep} hours"
    runs = _runs(hours, 0, 23)
    parts = []
    for a, b in runs:
        if a == b:
            parts.append(f"the {a:02d}:00 hour")
        else:
            parts.append(f"{a:02d}:00 through {b:02d}:59")
    return _join(parts)


def _dom_phrase(doms) -> str:
    return "on the " + _join(_ordinal(d) for d in sorted(doms)) + " day of the month"


def _dow_phrase(dows) -> str:
    runs = _runs(dows, 0, 6)
    parts = []
    for a, b in runs:
        if a == b:
            parts.append(DOW_LABELS[a])
        elif b == a + 1:
            parts.append(DOW_LABELS[a] + " and " + DOW_LABELS[b])
        else:
            parts.append(DOW_LABELS[a] + " through " + DOW_LABELS[b])
    return "on " + _join(parts)


def _month_phrase(months) -> str:
    runs = _runs(months, 1, 12)
    parts = []
    for a, b in runs:
        if a == b:
            parts.append(MONTH_LABELS[a])
        elif b == a + 1:
            parts.append(MONTH_LABELS[a] + " and " + MONTH_LABELS[b])
        else:
            parts.append(MONTH_LABELS[a] + " through " + MONTH_LABELS[b])
    return "in " + _join(parts)


def explain(s: CronSchedule) -> str:
    parts = [_time_phrase(s)]
    dom_restricted = not s.dom_star
    dow_restricted = not s.dow_star
    if dom_restricted and dow_restricted:
        parts.append(_dom_phrase(s.doms) + ", and also " + _dow_phrase(s.dows)
                     + " (either day condition is enough)")
    elif dom_restricted:
        parts.append(_dom_phrase(s.doms))
    elif dow_restricted:
        parts.append(_dow_phrase(s.dows))
    if len(s.months) != 12:
        parts.append(_month_phrase(s.months))
    text = ", ".join(parts)
    return text[0].upper() + text[1:] + "."
