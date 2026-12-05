from django.conf import settings
from django.db import models


class LoginThrottle(models.Model):
    """Failed sign-ins per account (ADR 0005: 5 failures lock it for 15 minutes)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="login_throttle"
    )
    failures = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.user} ({self.failures} failures)"
