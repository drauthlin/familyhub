"""Append-only audit log (CLAUDE.md: who, what, when for approvals, screen time, settings).

Rows can be created but never changed or deleted: the model and queryset refuse
it, and a Postgres trigger (migration 0002) blocks UPDATE and DELETE outright.
"""

from django.db import models


class AuditLogError(Exception):
    pass


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AuditLogError("The audit log is append-only.")

    def delete(self):
        raise AuditLogError("The audit log is append-only.")


class AuditLog(models.Model):
    class Source(models.TextChoices):
        KIOSK = "kiosk", "Kiosk"
        PWA = "pwa", "Phone/PWA"
        ADMIN = "admin", "Admin"
        SYSTEM = "system", "System"

    occurred_at = models.DateTimeField(db_index=True)
    # No FK constraint: profiles can be removed without touching audit rows.
    # actor_label keeps the name as it was at the time.
    actor = models.ForeignKey(
        "profiles.Profile",
        null=True,
        blank=True,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name="+",
    )
    actor_label = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=64, db_index=True)  # dotted, e.g. "pin.lockout"
    target_type = models.CharField(max_length=64, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    summary = models.CharField(max_length=300)
    metadata = models.JSONField(default=dict, blank=True)
    source = models.CharField(max_length=10, choices=Source.choices)
    client_ip = models.GenericIPAddressField(null=True, blank=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        ordering = ["-occurred_at", "-id"]

    def __str__(self) -> str:
        return f"{self.occurred_at:%Y-%m-%d %H:%M} {self.action}: {self.summary}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise AuditLogError("The audit log is append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AuditLogError("The audit log is append-only.")
