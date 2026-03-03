"""Timezone utility — parse UTC offset strings and format display times."""

from datetime import datetime, timezone, timedelta

# Pre-built list of UTC offset choices for Settings UI
TZ_CHOICES = [
    "UTC",
    "UTC+1", "UTC+2", "UTC+3", "UTC+3:30", "UTC+4", "UTC+4:30",
    "UTC+5", "UTC+5:30", "UTC+5:45", "UTC+6", "UTC+6:30",
    "UTC+7", "UTC+8", "UTC+9", "UTC+9:30", "UTC+10", "UTC+10:30",
    "UTC+11", "UTC+12",
    "UTC-1", "UTC-2", "UTC-3", "UTC-3:30", "UTC-4", "UTC-4:30",
    "UTC-5", "UTC-6", "UTC-7", "UTC-8", "UTC-9", "UTC-9:30",
    "UTC-10", "UTC-11", "UTC-12",
]


def parse_tz(tz_string: str) -> timezone:
    """Parse "UTC", "UTC+3", "UTC-5:30" etc. into a datetime.timezone."""
    s = tz_string.strip().upper()
    if s in ("UTC", "UTC+0", "UTC-0"):
        return timezone.utc

    sign = 1
    if "+" in s:
        _, offset_part = s.split("+", 1)
    elif s.count("-") >= 1 and s.index("-") > 0:
        _, offset_part = s.split("-", 1)
        sign = -1
    else:
        return timezone.utc

    parts = offset_part.split(":")
    try:
        hours = int(parts[0])
        minutes = int(parts[1]) if len(parts) > 1 else 0
    except (ValueError, IndexError):
        return timezone.utc

    return timezone(timedelta(hours=sign * hours, minutes=sign * minutes))


def display_now(tz_string: str) -> datetime:
    """Return current time in the given display timezone."""
    tz = parse_tz(tz_string)
    return datetime.now(timezone.utc).astimezone(tz)


def format_utc_as_display(utc_dt: datetime, tz_string: str, fmt: str = "%H:%M:%S") -> str:
    """Convert a UTC datetime to display timezone and format it."""
    tz = parse_tz(tz_string)
    local_dt = utc_dt.astimezone(tz)
    return local_dt.strftime(fmt)


def tz_label(tz_string: str) -> str:
    """Return a display label like 'UTC' or 'UTC+3'."""
    s = tz_string.strip().upper()
    return s if s.startswith("UTC") else "UTC"
