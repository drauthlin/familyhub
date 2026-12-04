"""PIN checks with lockout (CLAUDE.md: 5 wrong tries locks the profile for 5 minutes)."""

import logging
from dataclasses import dataclass
from datetime import timedelta

from django.contrib.auth.hashers import check_password
from django.db import transaction

from hub import audit
from hub.core import clock
from hub.profiles.models import Profile

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
LOCKOUT = timedelta(minutes=5)


@dataclass(frozen=True)
class PinResult:
    ok: bool
    locked_for: timedelta | None = None  # set when the profile is locked
    attempts_left: int | None = None  # set after a wrong PIN that did not lock


def verify_pin(profile_id: int, pin: str, request=None) -> PinResult:
    """Check a PIN atomically, counting failures and applying the lockout."""
    with transaction.atomic():
        profile = Profile.objects.select_for_update().get(pk=profile_id, is_active=True)
        remaining = profile.lock_remaining()
        if remaining:
            return PinResult(ok=False, locked_for=remaining)

        if profile.has_pin and check_password(pin, profile.pin_hash):
            if profile.failed_pin_attempts or profile.locked_until:
                profile.failed_pin_attempts = 0
                profile.locked_until = None
                profile.save(update_fields=["failed_pin_attempts", "locked_until", "updated_at"])
            return PinResult(ok=True)

        profile.failed_pin_attempts += 1
        if profile.failed_pin_attempts >= MAX_ATTEMPTS:
            profile.failed_pin_attempts = 0
            profile.locked_until = clock.now() + LOCKOUT
            profile.save(update_fields=["failed_pin_attempts", "locked_until", "updated_at"])
            log.warning("PIN lockout for profile %s", profile.slug)
            audit.record(
                "pin.lockout",
                f"{profile} locked out for {int(LOCKOUT.total_seconds() // 60)} minutes "
                f"after {MAX_ATTEMPTS} wrong PINs",
                source="kiosk",
                actor_label="kiosk",
                target=profile,
                metadata={"attempts": MAX_ATTEMPTS, "locked_until": profile.locked_until},
                request=request,
            )
            return PinResult(ok=False, locked_for=LOCKOUT)
        profile.save(update_fields=["failed_pin_attempts", "updated_at"])
        return PinResult(ok=False, attempts_left=MAX_ATTEMPTS - profile.failed_pin_attempts)
