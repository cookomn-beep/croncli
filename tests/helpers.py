"""Shared helpers for the test suite."""

import calendar
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def utc(y, mo, d, h=0, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc)


def local(tzname, y, mo, d, h=0, mi=0, fold=0):
    return datetime(y, mo, d, h, mi, tzinfo=ZoneInfo(tzname), fold=fold)


def naive_runs(expr_fields, start, count, dom_star, dow_star, limit_days=8 * 366):
    """Independent brute-force reference: walk minute by minute in naive time.

    expr_fields is a tuple of 5 sets. Used for property tests without timezones.
    """
    minutes, hours, doms, months, dows = expr_fields
    t = start.replace(second=0, microsecond=0) + timedelta(minutes=1)
    end = start + timedelta(days=limit_days)
    out = []
    while t <= end and len(out) < count:
        if t.month in months and t.hour in hours and t.minute in minutes:
            dow = (t.weekday() + 1) % 7
            dom_ok = t.day in doms
            dow_ok = dow in dows
            if (not dom_star and not dow_star):
                day_ok = dom_ok or dow_ok
            else:
                day_ok = dom_ok and dow_ok
            if day_ok:
                out.append(t)
        t += timedelta(minutes=1)
    return out
