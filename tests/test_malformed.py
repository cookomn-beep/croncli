"""Hostile expressions must raise CronSyntaxError, never crash."""

import unittest

from croncli.errors import CronSyntaxError
from croncli.parser import MAX_EXPRESSION_LENGTH, parse

BAD = {
    "empty": "",
    "whitespace": "   \t \n ",
    "one field": "*",
    "three fields": "* * *",
    "four fields": "* * * *",
    "six fields (seconds)": "0 0 0 1 1 *",
    "seven fields": "0 0 0 1 1 * 2026",
    "minute 60": "60 * * * *",
    "hour 24": "* 24 * * *",
    "dom 0": "* * 0 * *",
    "dom 32": "* * 32 * *",
    "month 0": "* * * 0 *",
    "month 13": "* * * 13 *",
    "dow 8": "* * * * 8",
    "reversed range": "5-1 * * * *",
    "reversed dow range": "* * * * FRI-MON",
    "reversed name range": "* * * DEC-JAN *",
    "step zero": "*/0 * * * *",
    "range step zero": "1-5/0 * * * *",
    "negative": "-1 * * * *",
    "negative in list": "1,-2 * * * *",
    "negative step": "*/-2 * * * *",
    "huge number": "99999999999999999999 * * * *",
    "huge step": "*/99999999999999 * * * *",
    "fullwidth digits": "\uff11 * * * *",
    "arabic digits": "\u0661 * * * *",
    "unicode star": "\u2217 * * * *",
    "emoji": "* * * * \U0001F600",
    "nbsp separator": "*\u00a0* * * *",
    "very long": "*" * (MAX_EXPRESSION_LENGTH + 1),
    "very long number": "1" * 5000 + " * * * *",
    "unknown shortcut": "@reboot",
    "unknown shortcut 2": "@every_minute",
    "shortcut plus field": "@daily *",
    "question mark": "* * * * ?",
    "L extension": "0 0 L * *",
    "W extension": "0 0 15W * *",
    "hash extension": "0 0 * * 5#3",
    "LW extension": "0 0 LW * *",
    "dow L": "0 0 * * 5L",
    "empty list item": "1,,2 * * * *",
    "trailing comma": "1, * * * *",
    "leading comma": ",1 * * * *",
    "missing step": "*/ * * * *",
    "missing value before slash": "/5 * * * *",
    "double slash": "*/2/3 * * * *",
    "open range": "5- * * * *",
    "open range start": "-5 * * * *",
    "double dash": "1--5 * * * *",
    "name in minute": "MON * * * *",
    "name in hour": "* JAN * * *",
    "name in dom": "* * MON * *",
    "bad month name": "* * * FOO *",
    "bad day name": "* * * * XYZ",
    "decimal": "1.5 * * * *",
    "plus sign": "+5 * * * *",
    "spaces inside list": "1, 2 * * *",
    "semicolon": "* * * * *; rm",
    "null byte": "* * * *\x00 *",
}


class MalformedExpressions(unittest.TestCase):
    pass


def _make(label, expr):
    def test(self):
        with self.assertRaises(CronSyntaxError, msg=label):
            parse(expr)
    return test


for i, (label, expr) in enumerate(BAD.items()):
    setattr(MalformedExpressions, f"test_{i:02d}_{label.replace(' ', '_').replace('(', '').replace(')', '')}",
            _make(label, expr))


class NonString(unittest.TestCase):
    def test_none(self):
        with self.assertRaises(CronSyntaxError):
            parse(None)

    def test_bytes(self):
        with self.assertRaises(CronSyntaxError):
            parse(b"* * * * *")


class ErrorMessages(unittest.TestCase):
    def test_message_names_field(self):
        with self.assertRaises(CronSyntaxError) as cm:
            parse("* 24 * * *")
        self.assertIn("hour", str(cm.exception))

    def test_message_for_step_zero(self):
        with self.assertRaises(CronSyntaxError) as cm:
            parse("*/0 * * * *")
        self.assertIn("step", str(cm.exception))

    def test_message_for_reversed_range(self):
        with self.assertRaises(CronSyntaxError) as cm:
            parse("5-1 * * * *")
        self.assertIn("reversed", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
