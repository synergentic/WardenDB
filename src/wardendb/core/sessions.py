"""Thread-safe approval queue and active agent grant management."""

from __future__ import annotations

import threading
from concurrent.futures import Future

from wardendb.core.events import BusMessage, EventBus
from wardendb.models import (
    AccessGrant,
    AccessLevel,
    AccessRequest,
    ApprovalDecision,
    ConnectionConfig,
    Permission,
)


class AccessManager:
    """Manages pending agent approval requests and active AccessGrants."""

    def __init__(self, event_bus: EventBus) -> None:
        self._bus = event_bus
        self._lock = threading.RLock()
        self._pending: dict[str, tuple[AccessRequest, Future[ApprovalDecision]]] = {}
        self._grants: dict[str, AccessGrant] = {}
        self._agent_index: dict[tuple[str, str], str] = {}

    def get_grant(self, agent_name: str, connection_id: str) -> AccessGrant | None:
        """Look up an active (non-revoked) grant for (agent_name, connection_id)."""
        key = (agent_name.strip().lower(), connection_id)
        with self._lock:
            grant_id = self._agent_index.get(key)
            if not grant_id:
                return None
            grant = self._grants.get(grant_id)
            if grant is None or grant.revoked or grant.access_level == AccessLevel.DENIED:
                return None
            return grant

    def get_grant_by_id(self, grant_id: str) -> AccessGrant | None:
        """Return a grant by its grant_id."""
        with self._lock:
            return self._grants.get(grant_id)

    def list_grants(self, include_revoked: bool = False) -> list[AccessGrant]:
        """Return active (or all) access grants."""
        with self._lock:
            grants = list(self._grants.values())
        if not include_revoked:
            grants = [g for g in grants if not g.revoked and g.access_level != AccessLevel.DENIED]
        return sorted(grants, key=lambda g: g.granted_at, reverse=True)

    def list_pending_requests(self) -> list[AccessRequest]:
        """Return all pending access requests awaiting owner response."""
        with self._lock:
            return [req for req, _ in self._pending.values()]

    def request_approval(
        self,
        agent_name: str,
        connection: ConnectionConfig,
        available_databases: list[str],
        reason: str | None = None,
    ) -> tuple[AccessRequest, Future[ApprovalDecision]]:
        """Create a pending AccessRequest and broadcast it to UI listeners."""
        req = AccessRequest(
            agent_name=agent_name.strip() or "Unknown Agent",
            connection_id=connection.id,
            connection_name=connection.name,
            db_type=connection.db_type,
            reason=reason,
            available_databases=available_databases,
        )
        fut: Future[ApprovalDecision] = Future()
        with self._lock:
            self._pending[req.request_id] = (req, fut)

        self._bus.publish(
            BusMessage(
                event_type="approval_requested",
                payload=req.model_dump(mode="json"),
            )
        )
        return req, fut

    def resolve_approval(self, request_id: str, decision: ApprovalDecision) -> AccessGrant | None:
        """Resolve a pending approval request, creating an AccessGrant if approved."""
        with self._lock:
            entry = self._pending.pop(request_id, None)
            if entry is None:
                return None
            req, fut = entry

            grant: AccessGrant | None = None
            if decision.access_level in (AccessLevel.ALL, AccessLevel.LIMITED):
                grant = AccessGrant(
                    agent_name=req.agent_name,
                    connection_id=req.connection_id,
                    connection_name=req.connection_name,
                    db_type=req.db_type,
                    access_level=decision.access_level,
                    allowed_databases=list(decision.allowed_databases),
                    allowed_permissions=list(decision.allowed_permissions),
                )
                key = (req.agent_name.strip().lower(), req.connection_id)
                old_id = self._agent_index.get(key)
                if old_id and old_id in self._grants:
                    self._grants[old_id] = self._grants[old_id].model_copy(update={"revoked": True})
                self._grants[grant.grant_id] = grant
                self._agent_index[key] = grant.grant_id

        if not fut.done():
            fut.set_result(decision)

        self._bus.publish(
            BusMessage(
                event_type="approval_resolved",
                payload={
                    "request_id": request_id,
                    "agent_name": req.agent_name,
                    "connection_id": req.connection_id,
                    "connection_name": req.connection_name,
                    "db_type": req.db_type.value,
                    "decision": decision.model_dump(mode="json"),
                    "grant": grant.model_dump(mode="json") if grant else None,
                },
            )
        )
        self._bus.publish(BusMessage(event_type="grants_changed", payload={}))
        return grant

    def cancel_pending(self, request_id: str) -> None:
        """Expire/deny a pending request (e.g., on timeout)."""
        self.resolve_approval(
            request_id,
            ApprovalDecision(access_level=AccessLevel.DENIED),
        )

    def update_grant(
        self,
        grant_id: str,
        access_level: AccessLevel,
        allowed_databases: list[str],
        allowed_permissions: list[Permission],
    ) -> AccessGrant | None:
        """Modify an existing active grant's databases or permissions."""
        with self._lock:
            existing = self._grants.get(grant_id)
            if existing is None or existing.revoked:
                return None
            updated = existing.model_copy(
                update={
                    "access_level": access_level,
                    "allowed_databases": list(allowed_databases),
                    "allowed_permissions": list(allowed_permissions),
                    "revoked": access_level == AccessLevel.DENIED,
                }
            )
            self._grants[grant_id] = updated

        self._bus.publish(BusMessage(event_type="grants_changed", payload={}))
        return updated

    def revoke_grant(self, grant_id: str) -> AccessGrant | None:
        """Revoke an active grant by grant_id."""
        with self._lock:
            existing = self._grants.get(grant_id)
            if existing is None:
                return None
            updated = existing.model_copy(update={"revoked": True})
            self._grants[grant_id] = updated
            key = (existing.agent_name.strip().lower(), existing.connection_id)
            if self._agent_index.get(key) == grant_id:
                del self._agent_index[key]

        self._bus.publish(BusMessage(event_type="grants_changed", payload={}))
        return updated

    def revoke_agent_connection(self, agent_name: str, connection_id: str) -> AccessGrant | None:
        """Revoke active grant for an (agent, connection) pair."""
        grant = self.get_grant(agent_name, connection_id)
        if grant is None:
            return None
        return self.revoke_grant(grant.grant_id)

    def get_active_summary(self) -> list[tuple[str, str]]:
        """Return [(agent_name, '<DB Type> <Connection Name>')] for tray display."""
        grants = self.list_grants()
        return [(g.agent_name, f"{g.db_type.display_name} {g.connection_name}") for g in grants]
