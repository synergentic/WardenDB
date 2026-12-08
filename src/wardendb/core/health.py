"""Connection health tracking, expiration deduplication, and renewal futures."""

from __future__ import annotations

import threading
import time
from concurrent.futures import Future

from wardendb.core.events import BusMessage, EventBus
from wardendb.models import ConnectionConfig, ConnectionHealth, utc_now


class ConnectionHealthManager:
    """Tracks live session health and coordinates deduplicated owner renewal prompts."""

    def __init__(self, event_bus: EventBus) -> None:
        self._bus = event_bus
        self._lock = threading.RLock()
        self._health: dict[str, ConnectionHealth] = {}
        self._pending_futures: dict[str, Future[bool]] = {}
        self._snoozed_until: dict[str, float] = {}

    def get(self, conn: ConnectionConfig) -> ConnectionHealth:
        """Return current ConnectionHealth snapshot for conn."""
        with self._lock:
            existing = self._health.get(conn.id)
            if existing is not None:
                return existing
            return ConnectionHealth(
                connection_id=conn.id,
                connection_name=conn.name,
                db_type=conn.db_type,
            )

    def list_all(self, connections: list[ConnectionConfig] | None = None) -> list[ConnectionHealth]:
        """Return ConnectionHealth items for all known/configured connections."""
        with self._lock:
            if connections is None:
                return list(self._health.values())
            return [self.get(c) for c in connections]

    def list_expired(self) -> list[ConnectionHealth]:
        """Return all connections currently in 'expired' state."""
        with self._lock:
            return [h for h in self._health.values() if h.status == "expired"]

    def mark_connected(self, conn: ConnectionConfig) -> ConnectionHealth:
        """Record a healthy active connection and resolve any waiting futures."""
        now = utc_now()
        should_emit = False
        fut: Future[bool] | None = None
        with self._lock:
            prev = self._health.get(conn.id)
            if prev is not None and prev.status in ("expired", "renewing", "error"):
                should_emit = True
            updated = ConnectionHealth(
                connection_id=conn.id,
                connection_name=conn.name,
                db_type=conn.db_type,
                status="connected",
                last_checked_at=now,
                last_connected_at=now,
                expired_since=None,
                last_error=None,
                waiting_agents=[],
            )
            self._health[conn.id] = updated
            self._snoozed_until.pop(conn.id, None)
            fut = self._pending_futures.pop(conn.id, None)

        if fut is not None and not fut.done():
            fut.set_result(True)
        if should_emit:
            self._bus.publish(
                BusMessage(event_type="connection_renewed", payload=updated.model_dump(mode="json"))
            )
        return updated

    def mark_renewing(self, conn: ConnectionConfig) -> ConnectionHealth:
        """Mark a connection as actively undergoing SSO/credential renewal."""
        now = utc_now()
        with self._lock:
            prev = self.get(conn)
            updated = prev.model_copy(
                update={
                    "connection_name": conn.name,
                    "db_type": conn.db_type,
                    "status": "renewing",
                    "last_checked_at": now,
                }
            )
            self._health[conn.id] = updated
            return updated

    def mark_expired(
        self,
        conn: ConnectionConfig,
        reason: str,
        waiting_agent: str | None = None,
    ) -> Future[bool]:
        """Mark a connection expired and return a shared Future[bool] for renewal."""
        now = utc_now()
        emit_notice = False
        with self._lock:
            prev = self.get(conn)
            agents = list(prev.waiting_agents)
            new_waiting = False
            if waiting_agent and waiting_agent not in agents:
                agents.append(waiting_agent)
                new_waiting = True

            was_expired = prev.status == "expired"
            updated = prev.model_copy(
                update={
                    "connection_name": conn.name,
                    "db_type": conn.db_type,
                    "status": "expired",
                    "last_checked_at": now,
                    "expired_since": prev.expired_since or now,
                    "last_error": reason,
                    "waiting_agents": agents,
                }
            )
            self._health[conn.id] = updated

            fut = self._pending_futures.get(conn.id)
            if fut is None or fut.done():
                fut = Future()
                self._pending_futures[conn.id] = fut

            snoozed = time.monotonic() < self._snoozed_until.get(conn.id, 0.0)
            if new_waiting or (not was_expired and not snoozed):
                emit_notice = True

        if emit_notice:
            self._bus.publish(
                BusMessage(
                    event_type="connection_expired",
                    payload=updated.model_dump(mode="json"),
                )
            )
        return fut

    def resolve_renewal(
        self,
        conn: ConnectionConfig,
        renewed: bool,
        error: str | None = None,
        snooze_minutes: int = 0,
    ) -> ConnectionHealth:
        """Complete a pending renewal attempt (success or dismissal/failure)."""
        if renewed:
            return self.mark_connected(conn)

        now = utc_now()
        with self._lock:
            prev = self.get(conn)
            if snooze_minutes > 0:
                self._snoozed_until[conn.id] = time.monotonic() + (snooze_minutes * 60.0)
            updated = prev.model_copy(
                update={
                    "connection_name": conn.name,
                    "db_type": conn.db_type,
                    "status": "expired",
                    "last_checked_at": now,
                    "expired_since": prev.expired_since or now,
                    "last_error": error or prev.last_error,
                    "waiting_agents": [],
                }
            )
            self._health[conn.id] = updated
            fut = self._pending_futures.pop(conn.id, None)

        if fut is not None and not fut.done():
            fut.set_result(False)

        self._bus.publish(
            BusMessage(
                event_type="connection_renewal_dismissed",
                payload=updated.model_dump(mode="json"),
            )
        )
        return updated

    def remove(self, connection_id: str) -> None:
        """Drop health tracking and unblock any waiters for a deleted connection."""
        with self._lock:
            self._health.pop(connection_id, None)
            self._snoozed_until.pop(connection_id, None)
            fut = self._pending_futures.pop(connection_id, None)
        if fut is not None and not fut.done():
            fut.set_result(False)
