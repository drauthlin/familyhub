"""Parent sign-in rules (ADR 0005): who may sign in, lockouts, fresh re-auth, audit."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.contrib.auth import login as auth_login
from django.db import transaction
from django_otp import login as otp_login
from django_otp import user_has_device
from django_otp.plugins.otp_totp.models import TOTPDevice

from hub import audit
from hub.accounts.models import LoginThrottle
from hub.core import clock
from hub.profiles.models import Profile

SESSION_AUTH_AT = "account_auth_at"
SESSION_SEEN = "account_seen"
SESSION_REAUTH_AT = "account_reauth_at"
SESSION_PENDING = "account_pending_login"
PENDING_SECONDS = 300

MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"


def parent_profile(user) -> Profile | None:
    """The parent Profile linked to a Django user, if any."""
    if not user or not user.is_authenticated or not user.is_active:
        return None
    profile = Profile.objects.filter(user=user, is_active=True).first()
    if profile is None or profile.is_kid:
        return None
    return profile


def may_sign_in(user) -> bool:
    """Parents (and the superuser who sets things up) sign in; kids don't yet."""
    return bool(user and user.is_active and (parent_profile(user) or user.is_superuser))


def has_second_factor(user) -> bool:
    return user_has_device(user, confirmed=True)


def confirmed_totp(user) -> TOTPDevice | None:
    return TOTPDevice.objects.filter(user=user, confirmed=True).first()


# --- Lockouts ----------------------------------------------------------------------


def locked_seconds(user) -> int:
    throttle = LoginThrottle.objects.filter(user=user).first()
    if throttle is None or throttle.locked_until is None:
        return 0
    remaining = (throttle.locked_until - clock.now()).total_seconds()
    return max(0, int(remaining) + 1) if remaining > 0 else 0


def record_failure(user, request, method: str) -> None:
    with transaction.atomic():
        throttle, _ = LoginThrottle.objects.select_for_update().get_or_create(user=user)
        throttle.failures += 1
        locked = throttle.failures >= settings.ACCOUNT_MAX_FAILURES
        if locked:
            throttle.failures = 0
            throttle.locked_until = clock.now() + timedelta(
                minutes=settings.ACCOUNT_LOCKOUT_MINUTES
            )
        throttle.save()
    audit.record(
        "account.signin_failed",
        f"Failed sign-in for {user.get_username()} ({method})",
        source="pwa",
        actor_label=user.get_username(),
        metadata={"method": method},
        request=request,
    )
    if locked:
        audit.record(
            "account.locked",
            f"{user.get_username()} locked for {settings.ACCOUNT_LOCKOUT_MINUTES} minutes",
            source="pwa",
            actor_label=user.get_username(),
            request=request,
        )


def clear_failures(user) -> None:
    LoginThrottle.objects.filter(user=user).update(failures=0, locked_until=None)


def unlock(user) -> None:
    clear_failures(user)


# --- Sessions --------------------------------------------------------------------------


def mark_verified(request) -> None:
    """The person just proved a second factor (or passkey) in this session."""
    request.session[SESSION_REAUTH_AT] = clock.now().timestamp()


def is_fresh(request) -> bool:
    at = request.session.get(SESSION_REAUTH_AT)
    if at is None:
        return False
    return clock.now().timestamp() - at <= settings.ACCOUNT_REAUTH_MINUTES * 60


def complete_sign_in(request, user, device, method: str) -> None:
    """Log in with a verified second factor (TOTP) and record it."""
    auth_login(request, user, backend=MODEL_BACKEND)
    otp_login(request, device)
    mark_verified(request)
    clear_failures(user)
    signed_in(request, user, method)


def signed_in(request, user, method: str) -> None:
    now = clock.now().timestamp()
    request.session[SESSION_AUTH_AT] = now
    request.session[SESSION_SEEN] = now
    audit.record(
        "account.signin",
        f"{user.get_username()} signed in ({method})",
        source="pwa",
        actor=parent_profile(user),
        actor_label=user.get_username(),
        metadata={"method": method},
        request=request,
    )


def set_pending(request, user, next_url: str) -> None:
    request.session[SESSION_PENDING] = {
        "user": user.pk,
        "at": clock.now().timestamp(),
        "next": next_url,
    }


def pop_pending(request, keep: bool = False) -> dict | None:
    pending = request.session.get(SESSION_PENDING)
    if not pending or clock.now().timestamp() - pending["at"] > PENDING_SECONDS:
        request.session.pop(SESSION_PENDING, None)
        return None
    if not keep:
        request.session.pop(SESSION_PENDING, None)
    return pending
