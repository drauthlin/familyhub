"""Single source of "now" so tests can freeze time without extra dependencies."""

from datetime import datetime

from django.utils import timezone


def now() -> datetime:
    """Current time, timezone-aware (UTC)."""
    return timezone.now()


def local_now() -> datetime:
    """Current time in the household time zone (settings.TIME_ZONE)."""
    return timezone.localtime(now())
