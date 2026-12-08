"""Thread-safe EventBus for real-time activity logs, approvals, and grant updates."""

from __future__ import annotations

import asyncio
import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from wardendb.models import ActivityEvent


@dataclass
class BusMessage:
    """Message emitted across GUI and Web UI subscribers."""

    event_type: str  # "activity", "approval_requested", "approval_resolved", "grants_changed"
    payload: dict[str, Any] = field(default_factory=dict)


SyncListener = Callable[[BusMessage], None]


class EventBus:
    """Broadcasts WardenDB events to wxPython UI, Web SSE streams, and recent history."""

    def __init__(self, max_history: int = 1000) -> None:
        self._lock = threading.RLock()
        self._history: deque[ActivityEvent] = deque(maxlen=max_history)
        self._sync_listeners: list[SyncListener] = []
        self._async_queues: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[BusMessage]]] = []

    def subscribe_sync(self, callback: SyncListener) -> Callable[[], None]:
        """Register a synchronous callback; returns an unsubscribe function."""
        with self._lock:
            self._sync_listeners.append(callback)

        def _unsub() -> None:
            with self._lock:
                if callback in self._sync_listeners:
                    self._sync_listeners.remove(callback)

        return _unsub

    def subscribe_async(
        self, loop: asyncio.AbstractEventLoop | None = None
    ) -> tuple[asyncio.Queue[BusMessage], Callable[[], None]]:
        """Register an asyncio Queue for SSE streaming; returns (queue, unsubscribe)."""
        target_loop = loop or asyncio.get_running_loop()
        queue: asyncio.Queue[BusMessage] = asyncio.Queue(maxsize=500)
        entry = (target_loop, queue)
        with self._lock:
            self._async_queues.append(entry)

        def _unsub() -> None:
            with self._lock:
                if entry in self._async_queues:
                    self._async_queues.remove(entry)

        return queue, _unsub

    def emit_activity(self, event: ActivityEvent) -> None:
        """Store an ActivityEvent in history and broadcast it."""
        with self._lock:
            self._history.append(event)
        self.publish(BusMessage(event_type="activity", payload=event.model_dump(mode="json")))

    def recent_activity(self, limit: int = 200) -> list[ActivityEvent]:
        """Return the most recent ActivityEvents in chronological order."""
        with self._lock:
            items = list(self._history)
        return items[-limit:] if limit > 0 else items

    def clear_activity(self) -> None:
        """Clear stored activity history."""
        with self._lock:
            self._history.clear()

    def publish(self, message: BusMessage) -> None:
        """Broadcast a BusMessage to all sync and async listeners."""
        with self._lock:
            sync_copy = list(self._sync_listeners)
            async_copy = list(self._async_queues)

        for cb in sync_copy:
            try:
                cb(message)
            except Exception:
                pass

        for target_loop, q in async_copy:
            if target_loop.is_closed():
                continue

            def _put(queue: asyncio.Queue[BusMessage] = q, msg: BusMessage = message) -> None:
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    queue.put_nowait(msg)
                except asyncio.QueueFull:
                    pass

            try:
                target_loop.call_soon_threadsafe(_put)
            except RuntimeError:
                pass
