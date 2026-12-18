import unittest
from datetime import datetime, timedelta

from croncli.errors import NoRunFound
from croncli.parser import parse
from croncli.scheduler import load_timezone, next_runs, parse_start
from helpers import utc


def runs(expr, start, n=1, tz=None):
    zone = load_timezone(tz)
    s = parse_start(start, zone)
    return next_runs(parse(expr), s, zone, n)


def plain(dts):
    return [d.strftime("%Y-%m-%d %H:%M") for d in dts]


class BasicNextRuns(unittest.TestCase):
    def test_every_minute(self):
        self.assertEqual(plain(runs("* * * * *", "2026-12-19 02:20", 3)),
                         ["2026-12-19 02:21", "2026-12-19 02:22", "2026-12-19 02:23"])

    def test_strictly_after_start_on_exact_match(self):
        # 02:20 matches "20 * * * *" but the start itself is not "next".
        self.assertEqual(plain(runs("20 * * * *", "2026-12-19 02:20")), ["2026-12-19 03:20"])

    def test_start_with_seconds_same_minute_is_past(self):
        self.assertEqual(plain(runs("20 * * * *", "2026-12-19 02:20:30")), ["2026-12-19 03:20"])

    def test_start_with_seconds_before_match(self):
        self.assertEqual(plain(runs("21 * * * *", "2026-12-19 02:20:30")), ["2026-12-19 02:21"])

    def test_hour_rollover(self):
        self.assertEqual(plain(runs("0 * * * *", "2026-12-19 23:30")), ["2026-12-20 00:00"])

    def test_day_rollover(self):
        self.assertEqual(plain(runs("30 1 * * *", "2026-12-19 02:00")), ["2026-12-20 01:30"])

    def test_year_rollover(self):
        self.assertEqual(plain(runs("0 0 1 1 *", "2026-12-31 23:59")), ["2027-01-01 00:00"])

    def test_step(self):
        self.assertEqual(plain(runs("*/15 * * * *", "2026-12-19 02:20", 4)),
                         ["2026-12-19 02:30", "2026-12-19 02:45", "2026-12-19 03:00", "2026-12-19 03:15"])

    def test_weekday_schedule(self):
        # 2026-12-19 is a Saturday; next weekday 09:00 is Monday 2026-12-21.
        self.assertEqual(plain(runs("0 9 * * MON-FRI", "2026-12-19 02:20", 2)),
                         ["2026-12-21 09:00", "2026-12-22 09:00"])

    def test_business_hours_every_15(self):
        self.assertEqual(plain(runs("*/15 9-17 * * MON-FRI", "2026-12-19 02:20", 3)),
                         ["2026-12-21 09:00", "2026-12-21 09:15", "2026-12-21 09:30"])

    def test_business_hours_end_of_window(self):
        # 17 is the last allowed hour, so 17:45 is followed by 09:00 next day.
        self.assertEqual(plain(runs("*/15 9-17 * * MON-FRI", "2026-12-21 17:45", 1)),
                         ["2026-12-22 09:00"])

    def test_friday_to_monday(self):
        self.assertEqual(plain(runs("*/15 9-17 * * MON-FRI", "2026-12-18 17:50", 1)),
                         ["2026-12-21 09:00"])

    def test_sunday_as_7(self):
        # 2026-12-20 is a Sunday.
        self.assertEqual(plain(runs("0 0 * * 7", "2026-12-19 02:20")), ["2026-12-20 00:00"])
        self.assertEqual(plain(runs("0 0 * * SUN", "2026-12-19 02:20")), ["2026-12-20 00:00"])

    def test_results_are_increasing(self):
        r = runs("7,23,41 * * * *", "2026-01-01 00:00", 200)
        self.assertEqual(r, sorted(r))
        self.assertEqual(len(set(r)), 200)

    def test_count_larger_than_available_returns_what_exists(self):
        # Only one more minute exists in the calendar after 9999-12-31 23:58.
        r = runs("* * * * *", "9999-12-31 23:58", 5)
        self.assertEqual(plain(r), ["9999-12-31 23:59"])


class Shortcuts(unittest.TestCase):
    def test_hourly(self):
        self.assertEqual(plain(runs("@hourly", "2026-12-19 02:20", 2)),
                         ["2026-12-19 03:00", "2026-12-19 04:00"])

    def test_daily(self):
        self.assertEqual(plain(runs("@daily", "2026-12-19 02:20")), ["2026-12-20 00:00"])

    def test_midnight_same_as_daily(self):
        self.assertEqual(runs("@midnight", "2026-12-19 02:20", 3), runs("@daily", "2026-12-19 02:20", 3))

    def test_weekly_is_sunday(self):
        self.assertEqual(plain(runs("@weekly", "2026-12-19 02:20", 2)),
                         ["2026-12-20 00:00", "2026-12-27 00:00"])

    def test_monthly(self):
        self.assertEqual(plain(runs("@monthly", "2026-12-19 02:20", 2)),
                         ["2027-01-01 00:00", "2027-02-01 00:00"])

    def test_yearly(self):
        self.assertEqual(plain(runs("@yearly", "2026-12-19 02:20", 2)),
                         ["2027-01-01 00:00", "2028-01-01 00:00"])

    def test_annually(self):
        self.assertEqual(runs("@annually", "2026-12-19 02:20", 2), runs("@yearly", "2026-12-19 02:20", 2))


class DayOfMonthDayOfWeekRule(unittest.TestCase):
    """Classic cron: if both DOM and DOW are restricted (neither starts with
    '*'), a day matches when EITHER matches. Otherwise both must match."""

    def test_either_matches(self):
        # "30 4 1,15 * 5": 04:30 on the 1st and 15th, plus every Friday.
        # From 2026-12-19: Fri 25 Dec, Fri 1 Jan (also the 1st), Fri 8, 15 Jan
        # (also the 15th), ... Mon 1 Feb, Fri 5 Feb, ..., Mon 15 Feb.
        got = plain(runs("30 4 1,15 * 5", "2026-12-19 00:00", 9))
        self.assertEqual(got, [
            "2026-12-25 04:30",
            "2027-01-01 04:30",
            "2027-01-08 04:30",
            "2027-01-15 04:30",
            "2027-01-22 04:30",
            "2027-01-29 04:30",
            "2027-02-01 04:30",
            "2027-02-05 04:30",
            "2027-02-12 04:30",
        ])

    def test_dom_matches_when_dow_does_not(self):
        # 2027-02-01 is a Monday, included because it is the 1st.
        self.assertIn("2027-02-01 04:30", plain(runs("30 4 1,15 * 5", "2027-01-31 00:00", 1)))

    def test_dow_star_means_dom_only(self):
        # "0 0 13 * *": only the 13th.
        self.assertEqual(plain(runs("0 0 13 * *", "2026-12-19 00:00", 2)),
                         ["2027-01-13 00:00", "2027-02-13 00:00"])

    def test_dom_star_means_dow_only(self):
        # Friday the 13th is NOT special here: "* " in DOM means only Friday counts.
        self.assertEqual(plain(runs("0 0 * * 5", "2026-12-19 00:00", 2)),
                         ["2026-12-25 00:00", "2027-01-01 00:00"])

    def test_friday_13th_with_and_semantics(self):
        # DOM restricted, DOW is "*": both must match, so only the 13th, any weekday.
        got = plain(runs("0 0 13 * *", "2026-01-01 00:00", 12))
        self.assertTrue(all(g[8:10] == "13" for g in got))

    def test_both_restricted_friday_13th_is_union_not_intersection(self):
        # "0 0 13 * FRI": the 13th OR any Friday.
        got = plain(runs("0 0 13 * FRI", "2026-02-01 00:00", 6))
        # Feb 2026: Fri 6, Fri 13, Fri 20, Fri 27, Fri 6 Mar, Fri 13 Mar.
        self.assertEqual(got, [
            "2026-02-06 00:00", "2026-02-13 00:00", "2026-02-20 00:00",
            "2026-02-27 00:00", "2026-03-06 00:00", "2026-03-13 00:00",
        ])
        # A 13th that is not Friday is included: 2026-04-13 is a Monday.
        self.assertEqual(plain(runs("0 0 13 * FRI", "2026-04-11 00:00", 1)), ["2026-04-13 00:00"])

    def test_star_step_in_dom_is_treated_as_star(self):
        # "0 0 */10 * MON": DOM starts with '*', so AND: Mondays whose day is 1,11,21,31.
        got = plain(runs("0 0 */10 * MON", "2026-01-01 00:00", 4))
        for g in got:
            d = datetime.strptime(g, "%Y-%m-%d %H:%M")
            self.assertEqual(d.weekday(), 0, g)
            self.assertIn(d.day, (1, 11, 21, 31), g)

    def test_star_step_in_dow_is_treated_as_star(self):
        # "0 0 15 * */2": DOW starts with '*', so AND: the 15th only if DOW in {0,2,4,6}.
        got = plain(runs("0 0 15 * */2", "2026-01-01 00:00", 6))
        for g in got:
            d = datetime.strptime(g, "%Y-%m-%d %H:%M")
            self.assertEqual(d.day, 15, g)
            self.assertIn((d.weekday() + 1) % 7, (0, 2, 4, 6), g)

    def test_full_range_dom_counts_as_restricted(self):
        # "0 0 1-31 * MON": DOM does not start with '*', so OR: every day.
        got = plain(runs("0 0 1-31 * MON", "2026-12-19 00:00", 3))
        self.assertEqual(got, ["2026-12-20 00:00", "2026-12-21 00:00", "2026-12-22 00:00"])

    def test_month_still_must_match_under_or_rule(self):
        # "0 0 1 6 MON": June only; within June, the 1st or any Monday.
        got = plain(runs("0 0 1 6 MON", "2026-01-01 00:00", 8))
        for g in got:
            d = datetime.strptime(g, "%Y-%m-%d %H:%M")
            self.assertEqual(d.month, 6, g)
            self.assertTrue(d.day == 1 or d.weekday() == 0, g)
        self.assertEqual(got[0], "2026-06-01 00:00")


class MonthLengthsAndLeapYears(unittest.TestCase):
    def test_31st_skips_short_months(self):
        got = plain(runs("0 0 31 * *", "2026-01-31 00:00", 6))
        self.assertEqual(got, [
            "2026-03-31 00:00", "2026-05-31 00:00", "2026-07-31 00:00",
            "2026-08-31 00:00", "2026-10-31 00:00", "2026-12-31 00:00",
        ])

    def test_30th_in_february_never_but_march_ok(self):
        self.assertEqual(plain(runs("0 0 30 2,3 *", "2026-01-01 00:00")), ["2026-03-30 00:00"])

    def test_april_31_impossible(self):
        with self.assertRaises(NoRunFound):
            runs("0 0 31 4 *", "2026-01-01 00:00")

    def test_feb_30_impossible(self):
        with self.assertRaises(NoRunFound):
            runs("0 0 30 2 *", "2026-01-01 00:00")

    def test_feb_31_impossible(self):
        with self.assertRaises(NoRunFound):
            runs("0 0 31 2 *", "2026-01-01 00:00")

    def test_leap_day_2028(self):
        self.assertEqual(plain(runs("0 0 29 2 *", "2027-03-01 00:00", 2)),
                         ["2028-02-29 00:00", "2032-02-29 00:00"])

    def test_2028_february_has_29_days(self):
        self.assertEqual(plain(runs("0 0 28,29 2 *", "2028-02-27 12:00", 2)),
                         ["2028-02-28 00:00", "2028-02-29 00:00"])

    def test_non_leap_2027_february_ends_on_28(self):
        self.assertEqual(plain(runs("0 0 28,29 2 *", "2027-02-27 12:00", 2)),
                         ["2027-02-28 00:00", "2028-02-28 00:00"])

    def test_2100_is_not_a_leap_year(self):
        # 2096 is leap, 2100 is divisible by 100 but not 400, next is 2104.
        self.assertEqual(plain(runs("0 0 29 2 *", "2096-03-01 00:00", 2)),
                         ["2104-02-29 00:00"])

    def test_2096_is_leap(self):
        self.assertEqual(plain(runs("0 0 29 2 *", "2095-01-01 00:00")), ["2096-02-29 00:00"])

    def test_2400_would_be_leap_but_2000_rule(self):
        # 2000 was a leap year (divisible by 400). Start just before it is in the past
        # relative to nothing special; just check the rule on a past date.
        self.assertEqual(plain(runs("0 0 29 2 *", "1999-03-01 00:00")), ["2000-02-29 00:00"])

    def test_leap_day_on_specific_weekday(self):
        # 2028-02-29 is just over 8 years after 2020-01-01, so the bounded search
        # stops before it when 3 results are asked for.
        got = plain(runs("0 0 29 2 *", "2020-01-01 00:00", 3))
        self.assertEqual(got, ["2020-02-29 00:00", "2024-02-29 00:00"])
        got = plain(runs("0 0 29 2 *", "2021-01-01 00:00", 3))
        self.assertEqual(got, ["2024-02-29 00:00", "2028-02-29 00:00"])

    def test_end_of_month_transition_february_to_march(self):
        self.assertEqual(plain(runs("0 0 1 * *", "2028-02-29 00:00")), ["2028-03-01 00:00"])

    def test_leap_day_last_minute(self):
        self.assertEqual(plain(runs("59 23 29 2 *", "2028-02-29 23:58")), ["2028-02-29 23:59"])


class NoRunWithinBound(unittest.TestCase):
    def test_error_message_mentions_bound(self):
        with self.assertRaises(NoRunFound) as cm:
            runs("0 0 30 2 *", "2026-01-01 00:00")
        self.assertIn("8 years", str(cm.exception))

    def test_search_is_bounded_and_fast(self):
        import time
        t0 = time.monotonic()
        with self.assertRaises(NoRunFound):
            runs("0 0 31 2 *", "2026-01-01 00:00")
        self.assertLess(time.monotonic() - t0, 5.0)

    def test_past_end_of_calendar(self):
        with self.assertRaises(NoRunFound):
            runs("* * * * *", "9999-12-31 23:59")


if __name__ == "__main__":
    unittest.main()
