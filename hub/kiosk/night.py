"""Night mode window (CLAUDE.md: dim after 9pm, wake on touch)."""

from datetime import time


def parse_hhmm(value: str) -> time:
    hour, minute = value.strip().split(":")
    return time(int(hour), int(minute))


def is_night(now: time, start: time, end: time) -> bool:
    """True when `now` is inside [start, end). Handles windows that cross midnight."""
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end
