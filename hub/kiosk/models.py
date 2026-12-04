import hashlib
import secrets

from django.db import models

from hub.core import clock


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class KioskDevice(models.Model):
    """A screen a parent enrolled as a kiosk (ADR 0002). Only the token hash is stored."""

    name = models.CharField(max_length=60)
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    is_active = models.BooleanField(default=True, help_text="Untick to revoke this screen.")
    enrolled_by = models.CharField(max_length=150, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @classmethod
    def enroll(cls, name: str, enrolled_by: str) -> tuple["KioskDevice", str]:
        """Create a device and return it with the raw token (shown to the browser once)."""
        token = secrets.token_urlsafe(32)
        device = cls.objects.create(
            name=name, token_hash=hash_token(token), enrolled_by=enrolled_by
        )
        return device, token

    @classmethod
    def from_token(cls, token: str | None) -> "KioskDevice | None":
        if not token:
            return None
        device = cls.objects.filter(token_hash=hash_token(token), is_active=True).first()
        if device:
            now = clock.now()
            if not device.last_seen_at or (now - device.last_seen_at).total_seconds() > 300:
                cls.objects.filter(pk=device.pk).update(last_seen_at=now)
        return device
