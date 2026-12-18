"""Error types. Every error raised on bad user input derives from CronError."""


class CronError(Exception):
    """Base class for input errors that should be reported without a traceback."""


class CronSyntaxError(CronError):
    """The cron expression is not valid."""


class TimezoneError(CronError):
    """The timezone name is unknown or timezone data is unavailable."""


class StartTimeError(CronError):
    """The start time could not be understood."""


class NoRunFound(CronError):
    """No matching time exists inside the bounded search window."""
