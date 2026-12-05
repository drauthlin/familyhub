"""In-process fan-out of "something changed" topics to SSE clients (ADR 0001).

Family Hub runs one uvicorn process, so subscribers live in memory. Publishing is
safe from any thread: sync Django views run in a worker thread, and the HA event
listener runs on the server's event loop.

Each subscriber keeps a *set* of pending topics, not a queue, so a burst of changes
(or a slow client) costs at most one refresh per topic.
"""

from __future__ import annotations

import asyncio
import threading

from django.conf import settings
from django.db import transaction

# What a page can listen for. Payloads carry no data: clients re-fetch the
# fragment they show, through the normal (access-checked) views.
TOPICS = frozenset({"calendar", "weather", "shopping", "notes", "points"})


class TooManySubscribers(Exception):
    pass


class Subscriber:
    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._pending: set[str] = set()
        self._wake = asyncio.Event()

    def _deliver(self, topic: str) -> None:  # runs on self._loop
        self._pending.add(topic)
        self._wake.set()

    def notify(self, topic: str) -> None:
        if not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._deliver, topic)

    async def wait(self, timeout: float) -> set[str]:
        """Pending topics, or an empty set if nothing arrived within `timeout` seconds."""
        if not self._pending:
            try:
                async with asyncio.timeout(timeout):
                    await self._wake.wait()
            except TimeoutError:
                return set()
        topics, self._pending = self._pending, set()
        self._wake.clear()
        return topics


class Broker:
    def __init__(self, max_subscribers: int = 20) -> None:
        self.max_subscribers = max_subscribers
        self._subscribers: set[Subscriber] = set()
        self._lock = threading.Lock()

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def subscribe(self) -> Subscriber:
        """Register a subscriber on the running event loop."""
        sub = Subscriber(asyncio.get_running_loop())
        with self._lock:
            if len(self._subscribers) >= self.max_subscribers:
                raise TooManySubscribers
            self._subscribers.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        with self._lock:
            self._subscribers.discard(sub)

    def publish(self, *topics: str) -> None:
        unknown = set(topics) - TOPICS
        if unknown:
            raise ValueError(f"Unknown live topic(s): {sorted(unknown)}")
        with self._lock:
            subscribers = list(self._subscribers)
        for sub in subscribers:
            for topic in topics:
                sub.notify(topic)


broker = Broker(max_subscribers=settings.LIVE_MAX_CLIENTS)


def publish_on_commit(*topics: str) -> None:
    """Tell screens to refresh once the current transaction (if any) commits."""
    transaction.on_commit(lambda: broker.publish(*topics))
