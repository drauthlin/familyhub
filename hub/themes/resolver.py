"""Pick the theme to show (M16): manual override, birthday, event, holiday, then season."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import date

from hub.core import clock
from hub.kiosk.access import current_profile
from hub.themes import calendar, personal, registry
from hub.themes.models import ThemeOverride
from hub.themes.registry import Theme

log = logging.getLogger(__name__)

PREVIEW_KEY = "theme_preview"
PREVIEW_SECONDS = 30


@dataclass(frozen=True)
class Resolved:
    theme: Theme
    reason: str
    source: str  # "override" | "birthday" | "event" | "holiday" | "season" | "person" | ...
    preview_seconds: int = 0
    greeting: str = ""  # "Happy birthday Brian" on a shown birthday, else ""


def _until(day: date) -> str:
    return f"{day:%b} {day.day}"


def _resolve(today: date) -> Resolved:
    override = ThemeOverride.current()
    if override is not None and override.is_active_on(today):
        theme = registry.get(override.slug)
        if theme is not None:
            when = f"until {_until(override.ends_on)}" if override.ends_on else "(until cleared)"
            return Resolved(theme, f"Manual override {when}", "override")
    names = personal.birthday_names(today)
    if names:
        who = personal.join_names(names)
        return Resolved(
            registry.THEMES["birthday"],
            f"Birthday: {who}",
            "birthday",
            greeting=f"Happy birthday {who}",
        )
    match = personal.event_today(today)
    if match is not None:
        span = calendar.span_label(
            match.start, match.end, with_years=not match.event.repeats_yearly
        )
        return Resolved(match.theme, f"Event: {match.event.name} ({span})", "event")
    window = calendar.holiday_for(today)
    if window is not None:
        theme = registry.get(window.slug)
        if theme is not None:
            return Resolved(theme, f"Holiday: {window.label}", "holiday")
    theme = registry.get(calendar.season_for(today)) or registry.DEFAULT
    return Resolved(theme, f"Season: {theme.name}", "season")


def personal_theme(profile) -> Theme | None:
    """The theme this person chose, if they may still use it (None means follow the house)."""
    if profile is None or not profile.theme:
        return None
    if profile.is_kid and profile.theme_locked:  # a lock only ever applies to kids
        return None
    theme = registry.get(profile.theme)
    if theme is None or (profile.is_kid and not theme.kid_ok):
        return None
    return theme


def active_theme(today: date, profile=None) -> Resolved:
    """The theme for `today`, for this person if given. Never raises: errors mean Default."""
    try:
        own = personal_theme(profile)
        if own is not None:
            return Resolved(own, "Your own theme", "person")
        return _resolve(today)
    except Exception:
        log.warning("Theme resolution failed; using the Default theme", exc_info=True)
        return Resolved(registry.DEFAULT, "Default look (theme error)", "default")


# --- Preview: a parent tries a theme for a few seconds ---------------------------------


def set_preview(request, slug: str) -> None:
    if registry.get(slug) is None:
        raise ValueError(f"Unknown theme: {slug}")
    request.session[PREVIEW_KEY] = {
        "slug": slug,
        "until": clock.now().timestamp() + PREVIEW_SECONDS,
    }


def _preview(request) -> Resolved | None:
    data = request.session.get(PREVIEW_KEY)
    if not data:
        return None
    remaining = data.get("until", 0) - clock.now().timestamp()
    theme = registry.get(data.get("slug", ""))
    if remaining <= 0 or theme is None:
        request.session.pop(PREVIEW_KEY, None)
        return None
    return Resolved(theme, "Preview (goes back shortly)", "preview", math.ceil(remaining))


def _open_profile(request):
    """Whoever's view is open on this screen, without keeping an idle session alive."""
    try:
        if getattr(request, "session", None) is None:
            return None
        return current_profile(request, touch=False)
    except Exception:
        log.warning(
            "Could not look up the open person view; using the household theme", exc_info=True
        )
        return None


def for_request(request) -> Resolved:
    """What this browser should show now: a live preview, else the open person's theme,
    else the household theme."""
    try:
        if getattr(request, "session", None) is not None:
            preview = _preview(request)
            if preview is not None:
                return preview
    except Exception:
        log.warning("Theme preview failed; ignoring it", exc_info=True)
    return active_theme(clock.local_now().date(), _open_profile(request))
