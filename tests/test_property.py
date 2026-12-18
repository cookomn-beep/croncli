"""Deterministic randomized (property-style) tests.

Random cron expressions are generated from a fixed seed and compared with an
independent brute-force reference that walks minute by minute. The generator
and the reference do not import the parser's field logic; they only use the
public parse() result to get the field sets... so to stay independent, the
reference re-derives the sets from the generated description itself.
"""

import random
import unittest
from datetime import datetime, timedelta, timezone

from croncli.parser import parse
from croncli.scheduler import load_timezone, next_runs, parse_start

SEED = 20261219


def gen_field(rng, low, high, names=None):
    """Return (text, set_of_values, starts_with_star)."""
    kind = rng.choice(["star", "star", "value", "list", "range", "starstep", "rangestep", "valuestep"])

    def fmt(v):
        if names and rng.random() < 0.5:
            return names[v]
        return str(v)

    if kind == "star":
        return "*", set(range(low, high + 1)), True
    if kind == "value":
        v = rng.randint(low, high)
        return fmt(v), {v}, False
    if kind == "list":
        vs = [rng.randint(low, high) for _ in range(rng.randint(1, 4))]
        return ",".join(fmt(v) for v in vs), set(vs), False
    if kind == "range":
        a, b = sorted([rng.randint(low, high), rng.randint(low, high)])
        return f"{fmt(a)}-{fmt(b)}", set(range(a, b + 1)), False
    if kind == "starstep":
        n = rng.randint(1, max(2, (high - low) // 2))
        return f"*/{n}", set(range(low, high + 1, n)), True
    if kind == "rangestep":
        a, b = sorted([rng.randint(low, high), rng.randint(low, high)])
        n = rng.randint(1, 5)
        return f"{a}-{b}/{n}", set(range(a, b + 1, n)), False
    a = rng.randint(low, high)
    n = rng.randint(1, 7)
    return f"{a}/{n}", set(range(a, high + 1, n)), False


MONTH_NAMES = [None, "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
DOW_NAMES = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def gen_expr(rng):
    m = gen_field(rng, 0, 59)
    h = gen_field(rng, 0, 23)
    dom = gen_field(rng, 1, 31)
    mon = gen_field(rng, 1, 12, MONTH_NAMES)
    # Names are only used for single values here: a range like SAT-SUN is
    # numerically 6-7 but reads as reversed when written with names.
    dow = gen_field(rng, 0, 7, None)
    if rng.random() < 0.3 and dow[0].isdigit():
        dow = (DOW_NAMES[int(dow[0])], dow[1], dow[2])
    dows = {0 if v == 7 else v for v in dow[1]}
    text = " ".join(f[0] for f in (m, h, dom, mon, dow))
    return text, (m[1], h[1], dom[1], mon[1], dows), dom[2], dow[2]


def brute(fields, dom_star, dow_star, start, count, max_days):
    minutes, hours, doms, months, dows = fields
    t = start + timedelta(minutes=1)
    end = start + timedelta(days=max_days)
    out = []
    while t <= end and len(out) < count:
        if (t.minute in minutes and t.hour in hours and t.month in months):
            dom_ok = t.day in doms
            dow_ok = ((t.weekday() + 1) % 7) in dows
            ok = (dom_ok or dow_ok) if (not dom_star and not dow_star) else (dom_ok and dow_ok)
            if ok:
                out.append(t)
        t += timedelta(minutes=1)
    return out


class PropertyAgainstBruteForce(unittest.TestCase):
    def test_random_expressions_utc(self):
        rng = random.Random(SEED)
        checked = 0
        for i in range(150):
            text, fields, dom_star, dow_star = gen_expr(rng)
            start = datetime(2026, 1, 1) + timedelta(minutes=rng.randint(0, 3 * 366 * 24 * 60))
            # impossible combinations (e.g. 31st of February only) are skipped
            expected = brute(fields, dom_star, dow_star, start, 3, 400)
            if len(expected) < 3:
                continue
            tz = timezone.utc
            got = next_runs(parse(text), start.replace(tzinfo=tz), tz, 3)
            self.assertEqual([g.replace(tzinfo=None) for g in got], expected,
                             f"expr={text!r} start={start}")
            checked += 1
        self.assertGreater(checked, 100, "too few usable random cases")

    def test_random_expressions_fixed_offset_zone(self):
        rng = random.Random(SEED + 1)
        tz = load_timezone("Asia/Shanghai")
        checked = 0
        for i in range(60):
            text, fields, dom_star, dow_star = gen_expr(rng)
            start = datetime(2027, 1, 1) + timedelta(minutes=rng.randint(0, 366 * 24 * 60))
            expected = brute(fields, dom_star, dow_star, start, 2, 400)
            if len(expected) < 2:
                continue
            got = next_runs(parse(text), start.replace(tzinfo=tz), tz, 2)
            self.assertEqual([g.replace(tzinfo=None) for g in got], expected,
                             f"expr={text!r} start={start}")
            checked += 1
        self.assertGreater(checked, 40)

    def test_random_dst_zone_runs_are_strictly_increasing_instants(self):
        rng = random.Random(SEED + 2)
        tz = load_timezone("America/New_York")
        for i in range(60):
            text, fields, dom_star, dow_star = gen_expr(rng)
            start_local = datetime(2026, 2, 20) + timedelta(minutes=rng.randint(0, 30 * 24 * 60))
            start = parse_start(start_local.strftime("%Y-%m-%d %H:%M"), tz) \
                if not _in_gap(start_local, tz) else start_local.replace(tzinfo=tz, fold=0)
            try:
                got = next_runs(parse(text), start, tz, 20)
            except Exception as exc:
                if type(exc).__name__ == "NoRunFound":
                    continue
                raise
            inst = [g.astimezone(timezone.utc) for g in got]
            self.assertEqual(inst, sorted(inst), text)
            self.assertEqual(len(set(inst)), len(inst), text)
            for g in inst:
                self.assertGreater(g, start.astimezone(timezone.utc), text)
                ln = g.astimezone(tz)
                self.assertIn(ln.minute, fields[0], text)
                self.assertIn(ln.hour, fields[1], text)
                self.assertIn(ln.month, fields[3], text)

    def test_every_run_matches_and_nothing_between(self):
        """For a handful of expressions, check no matching minute is skipped."""
        rng = random.Random(SEED + 3)
        for i in range(30):
            text, fields, dom_star, dow_star = gen_expr(rng)
            start = datetime(2026, 6, 1, 12, 0)
            expected = brute(fields, dom_star, dow_star, start, 10, 800)
            if len(expected) < 10:
                continue
            tz = timezone.utc
            got = [g.replace(tzinfo=None) for g in next_runs(parse(text), start.replace(tzinfo=tz), tz, 10)]
            self.assertEqual(got, expected, text)


def _in_gap(naive, tz):
    a = naive.replace(tzinfo=tz)
    return a.astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None) != naive


if __name__ == "__main__":
    unittest.main()
