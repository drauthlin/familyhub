from django.db import connection
from django.db.utils import DatabaseError
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from hub.integrations.homeassistant import HomeAssistantError, get_adapter
from hub.live import ha_stream
from hub.live.bus import broker


@require_GET
def healthz(request):
    """Liveness/readiness for docker-compose. Never includes secrets."""
    db_ok = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        db_ok = False

    try:
        ha = get_adapter().health()
        ha_payload = {"mode": ha.mode, "ok": ha.ok, "detail": ha.detail}
    except HomeAssistantError as exc:
        ha_payload = {"mode": "unknown", "ok": False, "detail": str(exc)}

    # HA being down degrades the kiosk but does not make the app unhealthy.
    status = 200 if db_ok else 503
    return JsonResponse(
        {
            "status": "ok" if db_ok else "error",
            "db": db_ok,
            "ha": ha_payload,
            "live": {"screens": broker.subscriber_count, "ha_events": ha_stream.status_payload()},
        },
        status=status,
    )
