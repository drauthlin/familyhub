"""The one way to write an audit entry."""

from __future__ import annotations

import logging
import re
from typing import Any

from hub.audit.models import AuditLog
from hub.core import clock

log = logging.getLogger(__name__)

# Never store values under keys that name a secret, however they arrive (defense
# in depth). Matches whole words: "pin", "new_pin", "pin_hash", "ha_token", but
# not "pin_changed".
SECRET_KEY_RE = re.compile(
    r"(^|_)(pin|pins|token|password|passwd|secret|cookie|authorization|api_key)(_hash)?$",
    re.IGNORECASE,
)
REDACTED = "[redacted]"


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: REDACTED if SECRET_KEY_RE.search(str(k)) else _scrub(v) for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [_scrub(v) for v in value]
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return str(value)


def _client_ip(request) -> str | None:
    # Behind Caddy (TLS milestone) this becomes the forwarded address.
    return request.META.get("REMOTE_ADDR") if request is not None else None


def record(
    action: str,
    summary: str,
    *,
    source: str,
    actor=None,
    actor_label: str = "",
    target=None,
    metadata: dict | None = None,
    request=None,
) -> AuditLog:
    """Append an audit entry.

    actor: a Profile, if a person on the kiosk did it.
    actor_label: who did it in words (defaults to the actor's name, or the
      signed-in admin user, or "system").
    target: any model instance the action was about.
    metadata: extra facts; keys that look secret are redacted.
    """
    if not actor_label:
        if actor is not None:
            actor_label = str(actor)
        elif request is not None and getattr(request, "user", None) is not None:
            actor_label = request.user.get_username() if request.user.is_authenticated else ""
        actor_label = actor_label or "system"

    entry = AuditLog.objects.create(
        occurred_at=clock.now(),
        actor=actor,
        actor_label=actor_label[:150],
        action=action,
        target_type=target._meta.label_lower if target is not None else "",
        target_id=str(target.pk) if target is not None else "",
        summary=summary[:300],
        metadata=_scrub(metadata or {}),
        source=source,
        client_ip=_client_ip(request),
    )
    log.info("audit %s by %s: %s", action, actor_label, summary)
    return entry
