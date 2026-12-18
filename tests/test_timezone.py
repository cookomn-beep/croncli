import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croncli.errors import StartTimeError, TimezoneError
from croncli.parser import parse
from croncli import scheduler
from croncli.scheduler import load_timezone, next_runs, parse_start
from helpers import local, utc


def runs(expr, start, n=1, tz=None):
    zone = load_timezone(tz)
    s = parse_start(start, zone)
    return next_runs(parse(expr), s, zone, n)


def iso(dts):
    return [d.isoformat() for d in dts]


class TimezoneBasics(unittest.TestCase):
    def test_default_is_utc(self):
        r = runs("0 0 * * *", "2026-12-19 02:20")
        self.assertEqual(r[0].utcoffset(), timedelta(0))

    def test_shanghai_offset(self):
        r = runs("0 0 * * *", "2026-12-19 02:20", tz="Asia/Shanghai")
        self.assertEqual(iso(r), ["2026-12-20T00:00:00+08:00"])

    def test_schedule_is_in_local_wall_time(self):
        # 09:00 in Tokyo is 00:00 UTC.
        r = runs("0 9 * * *", "2026-12-19 00:00", tz="Asia/Tokyo")
        self.assertEqual(r[0].astimezone(timezone.utc), utc(2026, 12, 19, 0, 0))

    def test_utc_aliases(self):
        for name in ("UTC", "utc", "Z", "GMT"):
            self.assertEqual(load_timezone(name), timezone.utc, name)

    def test_bad_timezone(self):
        for name in ("Mars/Base", "America/Nowhere", "/etc/passwd", "../UTC", "Not A Zone"):
            with self.assertRaises(TimezoneError, msg=name):
                load_timezone(name)

    def test_empty_timezone(self):
        with self.assertRaises(TimezoneError):
            load_timezone("   ")

    def test_missing_tz_database_fails_clearly(self):
        with mock.patch.object(scheduler, "ZoneInfo", side_effect=ZoneInfoNotFoundError("x")):
            with self.assertRaises(TimezoneError):
                load_timezone("Europe/Paris")

    def test_half_hour_zone(self):
        r = runs("30 5 * * *", "2026-12-19 00:00", tz="Asia/Kolkata")
        self.assertEqual(iso(r), ["2026-12-19T05:30:00+05:30"])

    def test_southern_hemisphere_zone(self):
        r = runs("0 12 * * *", "2026-12-19 00:00", tz="Australia/Sydney")
        self.assertEqual(iso(r), ["2026-12-19T12:00:00+11:00"])


class StartTimeParsing(unittest.TestCase):
    def test_space_and_t_separator(self):
        tz = timezone.utc
        self.assertEqual(parse_start("2026-12-19 02:20", tz), parse_start("2026-12-19T02:20", tz))

    def test_date_only_is_midnight(self):
        self.assertEqual(parse_start("2026-12-19", timezone.utc), utc(2026, 12, 19))

    def test_seconds(self):
        self.assertEqual(parse_start("2026-12-19 02:20:45", timezone.utc),
                         datetime(2026, 12, 19, 2, 20, 45, tzinfo=timezone.utc))

    def test_offset_is_converted(self):
        # 10:20 +08:00 is 02:20 UTC.
        self.assertEqual(parse_start("2026-12-19T10:20:00+08:00", timezone.utc), utc(2026, 12, 19, 2, 20))

    def test_z_suffix(self):
        self.assertEqual(parse_start("2026-12-19T02:20Z", timezone.utc), utc(2026, 12, 19, 2, 20))

    def test_offset_into_other_zone(self):
        tz = load_timezone("Asia/Shanghai")
        s = parse_start("2026-12-19T02:20:00Z", tz)
        self.assertEqual(s.strftime("%Y-%m-%d %H:%M"), "2026-12-19 10:20")

    def test_now(self):
        before = datetime.now(timezone.utc) - timedelta(seconds=5)
        s = parse_start(None, timezone.utc)
        after = datetime.now(timezone.utc) + timedelta(seconds=5)
        self.assertTrue(before <= s <= after)
        s2 = parse_start("now", timezone.utc)
        self.assertTrue(before <= s2 <= after)

    def test_bad_start_strings(self):
        bad = ["yesterday", "2026/12/19", "19-12-2026", "2026-13-01 00:00", "2026-02-30 00:00",
               "2026-12-19 24:00", "2026-12-19 02:60", "2026-12-19 02:20:60", "", "   ",
               "2026-12-19T02:20+99:00", "2026-12-19 02:20 UTC", "20261219", "٢٠٢٦-12-19",
               "2026-12-19 02:20:00+08:00 extra", "x" * 100]
        for b in bad:
            with self.assertRaises(StartTimeError, msg=repr(b)):
                parse_start(b, timezone.utc)

    def test_leap_day_start_valid_in_2028(self):
        self.assertEqual(parse_start("2028-02-29 12:00", timezone.utc), utc(2028, 2, 29, 12))

    def test_leap_day_start_invalid_in_2100(self):
        with self.assertRaises(StartTimeError):
            parse_start("2100-02-29 12:00", timezone.utc)


class SpringForward(unittest.TestCase):
    """US: 2026-03-08 02:00 -> 03:00 in America/New_York. 02:xx does not exist."""

    def test_skipped_time_does_not_run_that_day(self):
        r = runs("30 2 * * *", "2026-03-07 00:00", 3, tz="America/New_York")
        self.assertEqual(iso(r), [
            "2026-03-07T02:30:00-05:00",
            "2026-03-09T02:30:00-04:00",
            "2026-03-10T02:30:00-04:00",
        ])

    def test_every_minute_jumps_over_gap(self):
        r = runs("* * * * *", "2026-03-08 01:58", 3, tz="America/New_York")
        self.assertEqual(iso(r), [
            "2026-03-08T01:59:00-05:00",
            "2026-03-08T03:00:00-04:00",
            "2026-03-08T03:01:00-04:00",
        ])

    def test_gap_start_boundary_0200(self):
        r = runs("0 2 * * *", "2026-03-07 12:00", 2, tz="America/New_York")
        self.assertEqual(iso(r), ["2026-03-09T02:00:00-04:00", "2026-03-10T02:00:00-04:00"])
        r = runs("0 2 * * *", "2026-03-07 01:00", 2, tz="America/New_York")
        self.assertEqual(iso(r), ["2026-03-07T02:00:00-05:00", "2026-03-09T02:00:00-04:00"])

    def test_europe_london_gap(self):
        # UK: 2026-03-29 01:00 GMT -> 02:00 BST.
        r = runs("30 1 * * *", "2026-03-28 00:00", 3, tz="Europe/London")
        self.assertEqual(iso(r), [
            "2026-03-28T01:30:00+00:00",
            "2026-03-30T01:30:00+01:00",
            "2026-03-31T01:30:00+01:00",
        ])

    def test_southern_hemisphere_gap(self):
        # Sydney: 2026-10-04 02:00 AEST -> 03:00 AEDT.
        r = runs("30 2 * * *", "2026-10-03 00:00", 3, tz="Australia/Sydney")
        self.assertEqual(iso(r), [
            "2026-10-03T02:30:00+10:00",
            "2026-10-05T02:30:00+11:00",
            "2026-10-06T02:30:00+11:00",
        ])

    def test_lord_howe_half_hour_gap(self):
        # Lord Howe: 2026-10-04 02:00 -> 02:30 (30 minute shift). 02:15 skipped.
        r = runs("15 2 * * *", "2026-10-03 00:00", 2, tz="Australia/Lord_Howe")
        self.assertEqual(iso(r), [
            "2026-10-03T02:15:00+10:30",
            "2026-10-05T02:15:00+11:00",
        ])

    def test_start_inside_gap_is_rejected(self):
        with self.assertRaises(StartTimeError):
            parse_start("2026-03-08 02:30", load_timezone("America/New_York"))

    def test_absolute_start_near_gap(self):
        # 07:30Z on 2026-03-08 is 03:30 EDT, after the jump.
        r = runs("* * * * *", "2026-03-08T07:30:00Z", 1, tz="America/New_York")
        self.assertEqual(iso(r), ["2026-03-08T03:31:00-04:00"])

    def test_hourly_across_gap_has_23_hour_day_spacing(self):
        r = runs("@hourly", "2026-03-08 00:30", 4, tz="America/New_York")
        deltas = [b.astimezone(timezone.utc) - a.astimezone(timezone.utc) for a, b in zip(r, r[1:])]
        self.assertTrue(all(d == timedelta(hours=1) for d in deltas), deltas)


class FallBack(unittest.TestCase):
    """US: 2026-11-01 02:00 EDT -> 01:00 EST. 01:xx happens twice."""

    def test_repeated_time_runs_twice(self):
        r = runs("30 1 * * *", "2026-10-31 00:00", 4, tz="America/New_York")
        self.assertEqual(iso(r), [
            "2026-10-31T01:30:00-04:00",
            "2026-11-01T01:30:00-04:00",
            "2026-11-01T01:30:00-05:00",
            "2026-11-02T01:30:00-05:00",
        ])

    def test_every_minute_covers_repeated_hour(self):
        r = runs("* * * * *", "2026-11-01 00:59", 122, tz="America/New_York")
        instants = [d.astimezone(timezone.utc) for d in r]
        self.assertEqual(len(set(instants)), 122)
        self.assertEqual(instants, sorted(instants))
        for a, b in zip(instants, instants[1:]):
            self.assertEqual(b - a, timedelta(minutes=1))
        # 00:59 -> 01:00..01:59 twice (120) -> 02:00 (121) -> 02:01 (122)
        self.assertEqual(iso(r)[-1], "2026-11-01T02:01:00-05:00")
        self.assertEqual(iso(r)[0], "2026-11-01T01:00:00-04:00")
        self.assertEqual(iso(r)[59], "2026-11-01T01:59:00-04:00")
        self.assertEqual(iso(r)[60], "2026-11-01T01:00:00-05:00")

    def test_start_between_the_two_occurrences(self):
        # Start at the first 01:30 (-04:00). The second 01:30 (-05:00) is still ahead.
        r = runs("30 1 * * *", "2026-11-01T01:30:00-04:00", 2, tz="America/New_York")
        self.assertEqual(iso(r), ["2026-11-01T01:30:00-05:00", "2026-11-02T01:30:00-05:00"])

    def test_start_after_second_occurrence(self):
        r = runs("30 1 * * *", "2026-11-01T01:30:00-05:00", 1, tz="America/New_York")
        self.assertEqual(iso(r), ["2026-11-02T01:30:00-05:00"])

    def test_ambiguous_naive_start_uses_first_occurrence(self):
        s = parse_start("2026-11-01 01:15", load_timezone("America/New_York"))
        self.assertEqual(s.utcoffset(), timedelta(hours=-4))
        r = runs("* * * * *", "2026-11-01 01:15", 1, tz="America/New_York")
        self.assertEqual(iso(r), ["2026-11-01T01:16:00-04:00"])

    def test_europe_london_fall_back(self):
        # UK: 2026-10-25 02:00 BST -> 01:00 GMT.
        r = runs("30 1 * * *", "2026-10-24 00:00", 4, tz="Europe/London")
        self.assertEqual(iso(r), [
            "2026-10-24T01:30:00+01:00",
            "2026-10-25T01:30:00+01:00",
            "2026-10-25T01:30:00+00:00",
            "2026-10-26T01:30:00+00:00",
        ])

    def test_lord_howe_half_hour_fall_back(self):
        # Lord Howe: 2026-04-05 02:00 -> 01:30, so 01:30-01:59 repeats.
        r = runs("45 1 * * *", "2026-04-04 00:00", 4, tz="Australia/Lord_Howe")
        self.assertEqual(iso(r), [
            "2026-04-04T01:45:00+11:00",
            "2026-04-05T01:45:00+11:00",
            "2026-04-05T01:45:00+10:30",
            "2026-04-06T01:45:00+10:30",
        ])

    def test_hourly_across_fall_back_real_spacing(self):
        r = runs("@hourly", "2026-11-01 00:30", 4, tz="America/New_York")
        instants = [d.astimezone(timezone.utc) for d in r]
        for a, b in zip(instants, instants[1:]):
            self.assertEqual(b - a, timedelta(hours=1))


if __name__ == "__main__":
    unittest.main()


class UnusualTransitions(unittest.TestCase):
    """Zones where the clock jumps at midnight, or a whole day was skipped."""

    def test_santiago_midnight_gap_skips_daily_midnight_run(self):
        # Chile: 2026-09-06 00:00 -> 01:00, so 00:00 does not exist that day.
        r = runs("0 0 * * *", "2026-09-04 12:00", 3, tz="America/Santiago")
        self.assertEqual(iso(r), [
            "2026-09-05T00:00:00-04:00",
            "2026-09-07T00:00:00-03:00",
            "2026-09-08T00:00:00-03:00",
        ])

    def test_beirut_midnight_gap(self):
        # Lebanon: 2026-03-29 00:00 -> 01:00.
        r = runs("0 0 * * *", "2026-03-27 12:00", 3, tz="Asia/Beirut")
        self.assertEqual(iso(r), [
            "2026-03-28T00:00:00+02:00",
            "2026-03-30T00:00:00+03:00",
            "2026-03-31T00:00:00+03:00",
        ])

    def test_apia_skipped_whole_day(self):
        # Samoa skipped 2011-12-30 entirely when moving across the date line.
        r = runs("0 0 * * *", "2011-12-28 12:00", 3, tz="Pacific/Apia")
        self.assertEqual(iso(r), [
            "2011-12-29T00:00:00-10:00",
            "2011-12-31T00:00:00+14:00",
            "2012-01-01T00:00:00+14:00",
        ])

    def test_apia_skipped_day_with_day_of_week(self):
        # 2011-12-30 was a Friday; a Friday-only job simply misses it.
        r = runs("0 12 * * FRI", "2011-12-20 00:00", 3, tz="Pacific/Apia")
        self.assertEqual(iso(r), [
            "2011-12-23T12:00:00-10:00",
            "2012-01-06T12:00:00+14:00",
            "2012-01-13T12:00:00+14:00",
        ])
