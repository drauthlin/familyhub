"""SSE endpoint: tells open screens which panels to refresh (milestone 13)."""

from __future__ import annotations

from asgiref.sync import sync_to_async
from django.conf import settings
from django.http import HttpResponse, StreamingHttpResponse
from django.views.decorators.http import require_GET

from hub.kiosk.access import is_trusted_screen
from hub.live import ha_stream
from hub.live.bus import Broker, TooManySubscribers, broker

RETRY_MS = 5000


async def event_stream(target: Broker, heartbeat: float):
    """Yield SSE frames: topic names only, never data. Runs until the client leaves."""
    try:
        sub = target.subscribe()
    except TooManySubscribers:
        # Tell the browser to back off; EventSource retries after `retry`.
        yield "retry: 60000\nevent: busy\ndata: {}\n\n"
        return
    try:
        yield f"retry: {RETRY_MS}\nevent: hello\ndata: {{}}\n\n"
        while True:
            topics = await sub.wait(heartbeat)
            if not topics:
                yield ": keep-alive\n\n"
                continue
            for topic in sorted(topics):
                yield f"event: {topic}\ndata: {{}}\n\n"
    finally:
        target.unsubscribe(sub)


@require_GET
async def events(request):
    if not settings.LIVE_UPDATES:
        return HttpResponse(status=404)
    if not await sync_to_async(is_trusted_screen)(request):
        return HttpResponse("This screen isn't enrolled.", status=403)
    ha_stream.ensure_started()
    response = StreamingHttpResponse(
        event_stream(broker, settings.LIVE_HEARTBEAT_SECONDS),
        content_type="text/event-stream",
    )
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"  # for a reverse proxy (Caddy, milestone 14)
    return response
