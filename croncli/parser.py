"""Parser for standard 5-field cron expressions.

Supported syntax per field:

* ``*``
* a single value, e.g. ``5``
* a list, e.g. ``1,5,9``
* a range, e.g. ``1-5``
* steps: ``*/n``, ``a-b/n`` and ``a/n`` (meaning ``a-<max>/n``)
* names in the month field (JAN-DEC) and day-of-week field (SUN-SAT), any case
* 7 as Sunday in the day-of-week field
* whole-expression shortcuts: @yearly @annually @monthly @weekly @daily
  @midnight @hourly

Not supported (rejected with an error): seconds field (6 fields), ``?``,
``L``, ``W``, ``#``, @reboot, wrap-around ranges such as ``FRI-MON``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from croncli.errors import CronSyntaxError

MAX_EXPRESSION_LENGTH = 1000

MONTH_NAMES = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}
DOW_NAMES = {"SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6}

SHORTCUTS = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}


@dataclass(frozen=True)
class FieldSpec:
    name: str
    low: int
    high: int
    names: dict | None = None


FIELDS = (
    FieldSpec("minute", 0, 59),
    FieldSpec("hour", 0, 23),
    FieldSpec("day-of-month", 1, 31),
    FieldSpec("month", 1, 12, MONTH_NAMES),
    FieldSpec("day-of-week", 0, 7, DOW_NAMES),
)

_NUMBER = re.compile(r"[0-9]+\Z")
_NAME = re.compile(r"[A-Za-z]+\Z")


@dataclass(frozen=True)
class CronSchedule:
    """A parsed cron expression.

    ``minutes``, ``hours``, ``doms``, ``months`` and ``dows`` are frozensets of
    allowed values. Day-of-week values are normalised so that 7 (Sunday) is
    stored as 0.
    """

    source: str
    expanded: str
    minutes: frozenset
    hours: frozenset
    doms: frozenset
    months: frozenset
    dows: frozenset
    dom_star: bool
    dow_star: bool

    @property
    def either_day_rule(self) -> bool:
        """True when a day matches if DOM OR DOW matches (classic Vixie rule)."""
        return not self.dom_star and not self.dow_star

    def day_matches(self, dom: int, month: int, dow: int) -> bool:
        """``dow`` uses Python convention already converted: 0=Sunday..6=Saturday."""
        if month not in self.months:
            return False
        dom_ok = dom in self.doms
        dow_ok = dow in self.dows
        if self.either_day_rule:
            return dom_ok or dow_ok
        return dom_ok and dow_ok


def _parse_value(text: str, spec: FieldSpec) -> int:
    if _NUMBER.match(text):
        if len(text) > 4:
            raise CronSyntaxError(
                f"{spec.name}: number '{text[:20]}' is too large "
                f"(allowed {spec.low}-{spec.high})"
            )
        value = int(text)
    elif spec.names is not None and _NAME.match(text):
        key = text.upper()
        if key not in spec.names:
            raise CronSyntaxError(f"{spec.name}: unknown name '{text}'")
        value = spec.names[key]
    elif _NAME.match(text):
        raise CronSyntaxError(f"{spec.name}: names are not allowed here ('{text}')")
    else:
        raise CronSyntaxError(f"{spec.name}: invalid value '{text}'")
    if not spec.low <= value <= spec.high:
        raise CronSyntaxError(
            f"{spec.name}: value {value} is out of range ({spec.low}-{spec.high})"
        )
    return value


def _parse_step(text: str, spec: FieldSpec) -> int:
    if not _NUMBER.match(text):
        raise CronSyntaxError(f"{spec.name}: invalid step '{text}'")
    if len(text) > 4:
        raise CronSyntaxError(f"{spec.name}: step '{text[:20]}' is too large")
    step = int(text)
    if step == 0:
        raise CronSyntaxError(f"{spec.name}: step must be at least 1, got 0")
    return step


def _parse_item(item: str, spec: FieldSpec) -> set:
    if item == "":
        raise CronSyntaxError(f"{spec.name}: empty list item")
    if item.count("/") > 1:
        raise CronSyntaxError(f"{spec.name}: too many '/' in '{item}'")

    if "/" in item:
        base, step_text = item.split("/")
        step = _parse_step(step_text, spec)
    else:
        base, step = item, None

    if base == "*":
        start, end = spec.low, spec.high
    elif "-" in base:
        if base.count("-") > 1 or base.startswith("-"):
            raise CronSyntaxError(f"{spec.name}: invalid range '{base}'")
        a, b = base.split("-")
        if a == "" or b == "":
            raise CronSyntaxError(f"{spec.name}: invalid range '{base}'")
        start = _parse_value(a, spec)
        end = _parse_value(b, spec)
        if start > end:
            raise CronSyntaxError(
                f"{spec.name}: range '{base}' is reversed (start > end); "
                "wrap-around ranges are not supported"
            )
    else:
        if base == "":
            raise CronSyntaxError(f"{spec.name}: missing value before '/'")
        start = _parse_value(base, spec)
        # "a/n" means from a to the end of the field; a bare "a" is just a.
        end = spec.high if step is not None else start

    values = set(range(start, end + 1, step if step is not None else 1))
    if spec.name == "day-of-week" and 7 in values:
        values.discard(7)
        values.add(0)
    return values


def parse_field(text: str, spec: FieldSpec) -> frozenset:
    if text == "":
        raise CronSyntaxError(f"{spec.name}: empty field")
    values: set = set()
    for item in text.split(","):
        values |= _parse_item(item, spec)
    return frozenset(values)


def parse(expression: str) -> CronSchedule:
    """Parse a cron expression. Raises CronSyntaxError on invalid input."""
    if not isinstance(expression, str):
        raise CronSyntaxError("expression must be a string")
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise CronSyntaxError(
            f"expression is too long ({len(expression)} characters, "
            f"maximum {MAX_EXPRESSION_LENGTH})"
        )
    try:
        expression.encode("ascii")
    except UnicodeEncodeError:
        bad = next(ch for ch in expression if ord(ch) > 127)
        raise CronSyntaxError(
            f"expression contains a non-ASCII character {bad!r} (U+{ord(bad):04X})"
        ) from None

    source = expression
    text = expression.strip()
    if text == "":
        raise CronSyntaxError("expression is empty")

    if text.startswith("@"):
        key = text.lower()
        if key not in SHORTCUTS:
            known = " ".join(sorted(SHORTCUTS))
            raise CronSyntaxError(f"unknown shortcut '{text}' (known: {known})")
        text = SHORTCUTS[key]

    parts = text.split()
    if len(parts) != 5:
        hint = ""
        if len(parts) == 6:
            hint = " (6 fields looks like cron with seconds, which is not supported)"
        elif len(parts) == 7:
            hint = " (7 fields looks like cron with seconds and year, not supported)"
        raise CronSyntaxError(
            f"expected 5 fields (minute hour day-of-month month day-of-week), "
            f"got {len(parts)}{hint}"
        )

    for part, spec in zip(parts, FIELDS):
        for ch in "?#":
            if ch in part:
                raise CronSyntaxError(
                    f"{spec.name}: '{ch}' is not supported (no ?, L, W or # extensions)"
                )
        # L and W are only extension markers when not part of a name like JUL or WED.
        for token in re.split(r"[,/\-]", part):
            up = token.upper()
            # Any all-letter token made only of month/day name letters is left
            # to normal name validation, so JUL gets "names are not allowed here".
            if up.isalpha() and up not in ("L", "W", "LW"):
                continue
            if up.endswith("L") or up.endswith("W") or up == "L":
                raise CronSyntaxError(
                    f"{spec.name}: '{token}' uses an L/W extension, which is not supported"
                )

    parsed = [parse_field(part, spec) for part, spec in zip(parts, FIELDS)]
    return CronSchedule(
        source=source,
        expanded=text,
        minutes=parsed[0],
        hours=parsed[1],
        doms=parsed[2],
        months=parsed[3],
        dows=parsed[4],
        dom_star=parts[2].startswith("*"),
        dow_star=parts[4].startswith("*"),
    )
