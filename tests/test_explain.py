import unittest

from croncli.explain import explain
from croncli.parser import parse


def ex(e):
    return explain(parse(e))


class Explain(unittest.TestCase):
    def test_every_minute(self):
        self.assertEqual(ex("* * * * *"), "Every minute.")

    def test_hourly(self):
        self.assertEqual(ex("@hourly"), "Every hour on the hour.")

    def test_hourly_offset(self):
        self.assertEqual(ex("30 * * * *"), "Every hour at 30 minutes past the hour.")

    def test_step_minutes(self):
        self.assertEqual(ex("*/10 * * * *"), "Every 10 minutes.")

    def test_fixed_time(self):
        self.assertEqual(ex("5 4 * * *"), "At 04:05.")

    def test_weekdays(self):
        self.assertEqual(ex("0 9 * * 1-5"), "At 09:00, on Monday through Friday.")

    def test_weekend_list(self):
        self.assertEqual(ex("0 0 * * 0,6"), "At 00:00, on Sunday and Saturday.")

    def test_business_hours(self):
        self.assertEqual(ex("*/15 9-17 * * MON-FRI"),
                         "Every 15 minutes during 09:00 through 17:59, on Monday through Friday.")

    def test_or_rule_described(self):
        self.assertEqual(ex("30 4 1,15 * 5"),
                         "At 04:30, on the 1st and 15th day of the month, and also on Friday "
                         "(either day condition is enough).")

    def test_months(self):
        self.assertEqual(ex("0 0 1 1 *"), "At 00:00, on the 1st day of the month, in January.")

    def test_month_step_names(self):
        self.assertEqual(ex("0 12 * JAN-DEC/3 *"),
                         "At 12:00, in January, April, July and October.")

    def test_ordinals(self):
        self.assertIn("2nd, 3rd, 11th, 21st and 22nd", ex("0 0 2,3,11,21,22 * *"))

    def test_leap_day(self):
        self.assertEqual(ex("0 0 29 2 *"), "At 00:00, on the 29th day of the month, in February.")

    def test_ends_with_period_and_capital(self):
        for e in ["* * * * *", "1-5 * * * *", "15,45 8-10 * * *", "* 5 * * *", "0 */3 * * *"]:
            s = ex(e)
            self.assertTrue(s[0].isupper(), s)
            self.assertTrue(s.endswith("."), s)


if __name__ == "__main__":
    unittest.main()
