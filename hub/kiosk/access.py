"""Kiosk access rules (ADR 0002): enrolled devices and per-person kiosk sessions."""

from functools import wraps

from django.conf import settings
from django.shortcuts import render

from hub.core import clock
from hub.kiosk.models import KioskDevice
from hub.profiles.models import Profile

DEVICE_COOKIE = "fh_kiosk"
DEVICE_COOKIE_MAX_AGE = 5 * 365 * 24 * 3600
SESSION_PROFILE = "kiosk_profile_id"
SESSION_LAST_SEEN = "kiosk_last_seen"


def is_trusted_screen(request) -> bool:
    if not settings.KIOSK_REQUIRE_DEVICE:
        return True
    # A signed-in staff parent (with a second factor, ADR 0005) can see kiosk pages
    # to enroll a screen.
    if request.user.is_authenticated and request.user.is_staff and request.user.is_verified():
        return True
    return KioskDevice.from_token(request.COOKIES.get(DEVICE_COOKIE)) is not None


def kiosk_device_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not is_trusted_screen(request):
            return render(request, "kiosk/not_enrolled.html", status=403)
        return view(request, *args, **kwargs)

    return wrapper


def idle_limit_seconds(profile: Profile) -> int:
    if profile.is_kid:
        return settings.KIOSK_KID_IDLE_SECONDS
    return settings.KIOSK_PARENT_IDLE_SECONDS


def start_session(request, profile: Profile) -> None:
    request.session.cycle_key()
    request.session[SESSION_PROFILE] = profile.pk
    request.session[SESSION_LAST_SEEN] = clock.now().timestamp()


def end_session(request) -> None:
    request.session.pop(SESSION_PROFILE, None)
    request.session.pop(SESSION_LAST_SEEN, None)


def current_profile(request, touch: bool = True) -> Profile | None:
    """The person whose view is open, or None if there is none or it went idle.

    `touch=False` is for background refreshes (live updates, timers): they must
    not keep an idle kid session alive.
    """
    profile_id = request.session.get(SESSION_PROFILE)
    last_seen = request.session.get(SESSION_LAST_SEEN)
    if not profile_id or last_seen is None:
        return None
    profile = Profile.objects.filter(pk=profile_id, is_active=True).first()
    now = clock.now().timestamp()
    if profile is None or now - last_seen > idle_limit_seconds(profile):
        end_session(request)
        return None
    if touch:
        request.session[SESSION_LAST_SEEN] = now
    return profile
