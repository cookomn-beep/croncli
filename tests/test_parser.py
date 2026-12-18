import unittest

from croncli.errors import CronSyntaxError
from croncli.parser import parse


class StarAndValues(unittest.TestCase):
    def test_all_stars(self):
        s = parse("* * * * *")
        self.assertEqual(s.minutes, frozenset(range(60)))
        self.assertEqual(s.hours, frozenset(range(24)))
        self.assertEqual(s.doms, frozenset(range(1, 32)))
        self.assertEqual(s.months, frozenset(range(1, 13)))
        self.assertEqual(s.dows, frozenset(range(7)))

    def test_single_values(self):
        s = parse("5 4 3 2 1")
        self.assertEqual(s.minutes, {5})
        self.assertEqual(s.hours, {4})
        self.assertEqual(s.doms, {3})
        self.assertEqual(s.months, {2})
        self.assertEqual(s.dows, {1})

    def test_boundary_values_allowed(self):
        s = parse("0 0 1 1 0")
        self.assertEqual(s.minutes, {0})
        s = parse("59 23 31 12 6")
        self.assertEqual((s.minutes, s.hours, s.doms, s.months, s.dows),
                         ({59}, {23}, {31}, {12}, {6}))

    def test_leading_zeros(self):
        self.assertEqual(parse("05 004 * * *").minutes, {5})
        self.assertEqual(parse("05 004 * * *").hours, {4})

    def test_list(self):
        self.assertEqual(parse("1,15,30 * * * *").minutes, {1, 15, 30})

    def test_list_with_duplicates(self):
        self.assertEqual(parse("5,5,5 * * * *").minutes, {5})

    def test_range(self):
        self.assertEqual(parse("10-15 * * * *").minutes, {10, 11, 12, 13, 14, 15})

    def test_single_point_range(self):
        self.assertEqual(parse("7-7 * * * *").minutes, {7})

    def test_full_range_equals_star_values(self):
        self.assertEqual(parse("0-59 * * * *").minutes, parse("* * * * *").minutes)

    def test_list_of_ranges(self):
        self.assertEqual(parse("1-3,10-12,20 * * * *").minutes, {1, 2, 3, 10, 11, 12, 20})


class Steps(unittest.TestCase):
    def test_star_step(self):
        self.assertEqual(parse("*/15 * * * *").minutes, {0, 15, 30, 45})

    def test_range_step(self):
        self.assertEqual(parse("10-30/10 * * * *").minutes, {10, 20, 30})

    def test_range_step_not_aligned(self):
        self.assertEqual(parse("1-10/4 * * * *").minutes, {1, 5, 9})

    def test_value_step_goes_to_end_of_field(self):
        # Vixie cron: "5/15" means 5,20,35,50
        self.assertEqual(parse("5/15 * * * *").minutes, {5, 20, 35, 50})

    def test_value_step_in_hours(self):
        self.assertEqual(parse("* 3/6 * * *").hours, {3, 9, 15, 21})

    def test_step_larger_than_field(self):
        self.assertEqual(parse("*/100 * * * *").minutes, {0})

    def test_step_one(self):
        self.assertEqual(parse("*/1 * * * *").minutes, frozenset(range(60)))

    def test_step_in_list(self):
        self.assertEqual(parse("1,*/30 * * * *").minutes, {0, 1, 30})

    def test_hour_step(self):
        self.assertEqual(parse("* */6 * * *").hours, {0, 6, 12, 18})


class Names(unittest.TestCase):
    def test_month_names(self):
        self.assertEqual(parse("* * * JAN *").months, {1})
        self.assertEqual(parse("* * * DEC *").months, {12})

    def test_month_names_lowercase_and_mixed(self):
        self.assertEqual(parse("* * * jan-mar *").months, {1, 2, 3})
        self.assertEqual(parse("* * * Feb,aPr *").months, {2, 4})

    def test_day_names(self):
        self.assertEqual(parse("* * * * MON-FRI").dows, {1, 2, 3, 4, 5})
        self.assertEqual(parse("* * * * sun").dows, {0})
        self.assertEqual(parse("* * * * SAT").dows, {6})

    def test_day_name_range_to_sat(self):
        self.assertEqual(parse("* * * * FRI-SAT").dows, {5, 6})

    def test_seven_is_sunday(self):
        self.assertEqual(parse("* * * * 7").dows, {0})

    def test_zero_and_seven_same(self):
        self.assertEqual(parse("* * * * 0,7").dows, {0})

    def test_range_ending_in_seven(self):
        self.assertEqual(parse("* * * * 5-7").dows, {5, 6, 0})

    def test_names_in_steps(self):
        self.assertEqual(parse("* * * JAN-DEC/3 *").months, {1, 4, 7, 10})
        self.assertEqual(parse("* * * * MON/2").dows, {1, 3, 5, 0})  # end of DOW field is 7 = Sunday


class Shortcuts(unittest.TestCase):
    def check(self, shortcut, equivalent):
        a, b = parse(shortcut), parse(equivalent)
        self.assertEqual(
            (a.minutes, a.hours, a.doms, a.months, a.dows),
            (b.minutes, b.hours, b.doms, b.months, b.dows),
            shortcut,
        )

    def test_yearly(self):
        self.check("@yearly", "0 0 1 1 *")

    def test_annually(self):
        self.check("@annually", "0 0 1 1 *")

    def test_monthly(self):
        self.check("@monthly", "0 0 1 * *")

    def test_weekly(self):
        self.check("@weekly", "0 0 * * 0")

    def test_daily(self):
        self.check("@daily", "0 0 * * *")

    def test_midnight(self):
        self.check("@midnight", "0 0 * * *")

    def test_hourly(self):
        self.check("@hourly", "0 * * * *")

    def test_shortcut_case_insensitive(self):
        self.check("@DAILY", "0 0 * * *")

    def test_shortcut_surrounding_whitespace(self):
        self.check("  @hourly\t", "0 * * * *")

    def test_shortcut_weekly_dow_counts_as_restricted(self):
        s = parse("@weekly")
        self.assertFalse(s.dow_star)
        self.assertTrue(s.dom_star)


class DayRuleFlags(unittest.TestCase):
    def test_both_restricted(self):
        self.assertTrue(parse("0 0 1 * 1").either_day_rule)

    def test_dom_star(self):
        self.assertFalse(parse("0 0 * * 1").either_day_rule)

    def test_dow_star(self):
        self.assertFalse(parse("0 0 1 * *").either_day_rule)

    def test_dom_star_step_counts_as_star(self):
        # Vixie cron decides by whether the field starts with '*'.
        s = parse("0 0 */2 * 1")
        self.assertTrue(s.dom_star)
        self.assertFalse(s.either_day_rule)

    def test_full_range_is_restricted(self):
        s = parse("0 0 1-31 * 1")
        self.assertFalse(s.dom_star)
        self.assertTrue(s.either_day_rule)


class Whitespace(unittest.TestCase):
    def test_multiple_spaces_and_tabs(self):
        s = parse("  1 \t 2   3 4\t5  ")
        self.assertEqual((s.minutes, s.hours, s.doms, s.months, s.dows),
                         ({1}, {2}, {3}, {4}, {5}))


if __name__ == "__main__":
    unittest.main()
