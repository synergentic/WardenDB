"""Central WardenEngine coordinating connections, approvals, policy checks, and observability."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import anyio

from wardendb.adapters import create_adapter
from wardendb.config import AppConfig
from wardendb.core.events import EventBus
from wardendb.core.sessions import AccessManager
from wardendb.core.store import ConnectionStore
from wardendb.models import (
    AccessGrant,
    AccessLevel,
    ActivityEvent,
    ConnectionConfig,
    DatabaseType,
    QueryResult,
)
from wardendb.security.policy import PolicyEngine


class AccessDeniedError(PermissionError):
    """Raised when an agent lacks an active grant or required permission."""


class WardenEngine:
    """Core orchestrator used by the MCP server, Web UI, and wxPython desktop UI."""

    def __init__(
        self,
        config: AppConfig | None = None,
        store: ConnectionStore | None = None,
        event_bus: EventBus | None = None,
        access_manager: AccessManager | None = None,
        policy: PolicyEngine | None = None,
    ) -> None:
        self.config = config or AppConfig()
        self.event_bus = event_bus or EventBus()
        self.store = store or ConnectionStore(self.config.config_dir)
        self.access_manager = access_manager or AccessManager(self.event_bus)
        self.policy = policy or PolicyEngine()

    def _resolve_connection(self, connection_name: str) -> ConnectionConfig:
        conn = self.store.get_by_name(connection_name)
        if conn is None:
            available = ", ".join(c.name for c in self.store.list_connections()) or "(none)"
            raise ValueError(
                f"Unknown connection '{connection_name}'. Available connections: {available}"
            )
        return conn

    def _adapter_for(self, conn: ConnectionConfig):
        secret = self.store.get_secret(conn)
        return create_adapter(conn, secret)

    async def test_connection(self, connection_id: str) -> tuple[bool, str]:
        """Test a saved connection synchronously inside a worker thread."""
        conn = self.store.get_by_id(connection_id)
        if conn is None:
            return False, "Connection not found."
        adapter = self._adapter_for(conn)
        return await anyio.to_thread.run_sync(adapter.test_connection)

    async def fetch_connection_databases(self, connection_id: str) -> list[str]:
        """Fetch available databases for a connection (for UI approval & inspection)."""
        conn = self.store.get_by_id(connection_id)
        if conn is None:
            return []
        adapter = self._adapter_for(conn)
        try:
            dbs = await anyio.to_thread.run_sync(adapter.list_databases)
            if dbs:
                return dbs
        except Exception:
            pass
        return [conn.database] if conn.database else []

    def list_connections_for_agent(self) -> list[dict[str, Any]]:
        """Return safe non-secret metadata for all configured connections."""
        return [
            {
                "id": c.id,
                "name": c.name,
                "db_type": c.db_type.value,
                "db_type_label": c.db_type.display_name,
                "host": c.host,
                "account": c.account,
                "database": c.database,
            }
            for c in self.store.list_connections()
        ]

    async def request_access(
        self,
        agent_name: str,
        connection_name: str,
        reason: str | None = None,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        """Request owner approval for an agent to access a named database connection."""
        conn = self._resolve_connection(connection_name)
        existing = self.access_manager.get_grant(agent_name, conn.id)
        if existing is not None:
            return self._format_grant_response(existing, reused=True)

        available_dbs = await self.fetch_connection_databases(conn.id)
        req, fut = self.access_manager.request_approval(
            agent_name=agent_name,
            connection=conn,
            available_databases=available_dbs,
            reason=reason,
        )

        self.event_bus.emit_activity(
            ActivityEvent(
                agent_name=req.agent_name,
                connection_name=conn.name,
                db_type=conn.db_type,
                action="access_request",
                request_payload=f"Requesting access to {conn.db_type.display_name} ({conn.name})"
                + (f" — Reason: {reason}" if reason else ""),
                response_payload="Waiting for owner approval...",
                status="pending",
            )
        )

        timeout = (
            timeout_seconds if timeout_seconds is not None else self.config.approval_timeout_seconds
        )
        try:
            decision = await asyncio.wait_for(asyncio.wrap_future(fut), timeout=timeout)
        except TimeoutError:
            self.access_manager.cancel_pending(req.request_id)
            self.event_bus.emit_activity(
                ActivityEvent(
                    agent_name=req.agent_name,
                    connection_name=conn.name,
                    db_type=conn.db_type,
                    action="access_denied",
                    request_payload=f"Access request ({req.request_id})",
                    response_payload=f"Timed out after {timeout:.0f}s waiting for owner response.",
                    status="blocked",
                )
            )
            return {
                "granted": False,
                "access_level": AccessLevel.DENIED.value,
                "connection": conn.name,
                "db_type": conn.db_type.value,
                "message": "Access request timed out waiting for owner approval.",
            }

        if decision.access_level == AccessLevel.DENIED:
            self.event_bus.emit_activity(
                ActivityEvent(
                    agent_name=req.agent_name,
                    connection_name=conn.name,
                    db_type=conn.db_type,
                    action="access_denied",
                    request_payload=f"Access request to {conn.name}",
                    response_payload="Denied by owner.",
                    status="blocked",
                )
            )
            return {
                "granted": False,
                "access_level": AccessLevel.DENIED.value,
                "connection": conn.name,
                "db_type": conn.db_type.value,
                "message": "Owner denied access to this connection.",
            }

        grant = self.access_manager.get_grant(req.agent_name, conn.id)
        summary = (
            "Full access granted."
            if decision.access_level == AccessLevel.ALL
            else (
                f"Limited access granted. Databases: {decision.allowed_databases}; "
                f"Permissions: {[p.value for p in decision.allowed_permissions]}"
            )
        )
        self.event_bus.emit_activity(
            ActivityEvent(
                agent_name=req.agent_name,
                connection_name=conn.name,
                db_type=conn.db_type,
                action="access_granted",
                request_payload=f"Access request to {conn.name}",
                response_payload=summary,
                status="ok",
            )
        )
        if grant is None:
            return {
                "granted": False,
                "access_level": AccessLevel.DENIED.value,
                "message": "Grant was not stored.",
            }
        return self._format_grant_response(grant, reused=False)

    def get_access_status(self, agent_name: str, connection_name: str) -> dict[str, Any]:
        """Return current access status for an agent + connection."""
        conn = self._resolve_connection(connection_name)
        grant = self.access_manager.get_grant(agent_name, conn.id)
        if grant is None:
            return {
                "granted": False,
                "connection": conn.name,
                "db_type": conn.db_type.value,
                "message": "No active access grant. Call request_access first.",
            }
        return self._format_grant_response(grant, reused=True)

    def _require_grant(
        self, agent_name: str, connection_name: str
    ) -> tuple[ConnectionConfig, AccessGrant]:
        conn = self._resolve_connection(connection_name)
        grant = self.access_manager.get_grant(agent_name, conn.id)
        if grant is None:
            self.event_bus.emit_activity(
                ActivityEvent(
                    agent_name=agent_name,
                    connection_name=conn.name,
                    db_type=conn.db_type,
                    action="blocked",
                    request_payload=f"Unapproved call on '{conn.name}'",
                    response_payload="Blocked: no active owner grant. Call request_access first.",
                    status="blocked",
                )
            )
            raise AccessDeniedError(
                f"Agent '{agent_name}' does not have access to '{conn.name}'. "
                "Call request_access first."
            )
        return conn, grant

    async def list_databases(self, agent_name: str, connection_name: str) -> list[str]:
        """List databases visible to the agent under its active grant."""
        conn, grant = self._require_grant(agent_name, connection_name)
        start = time.perf_counter()
        if grant.access_level == AccessLevel.LIMITED:
            dbs = list(grant.allowed_databases)
        else:
            dbs = await self.fetch_connection_databases(conn.id)

        elapsed = round((time.perf_counter() - start) * 1000.0, 2)
        self.event_bus.emit_activity(
            ActivityEvent(
                agent_name=agent_name,
                connection_name=conn.name,
                db_type=conn.db_type,
                action="metadata",
                request_payload="list_databases()",
                response_payload=json.dumps({"databases": dbs}),
                status="ok",
                duration_ms=elapsed,
            )
        )
        return dbs

    async def list_tables(
        self,
        agent_name: str,
        connection_name: str,
        database: str,
        schema: str | None = None,
    ) -> list[dict[str, Any]]:
        """List tables or collections in an authorized database."""
        conn, grant = self._require_grant(agent_name, connection_name)
        decision = self.policy.check_database_access(grant, database)
        if not decision.allowed:
            self._emit_blocked(
                agent_name, conn, database, f"list_tables({database})", decision.reason
            )
            raise AccessDeniedError(decision.reason)

        start = time.perf_counter()
        adapter = self._adapter_for(conn)
        try:
            tables = await anyio.to_thread.run_sync(adapter.list_tables, database, schema)
        except Exception as exc:
            self._emit_error(
                agent_name, conn, database, "metadata", f"list_tables({database})", exc, start
            )
            raise

        elapsed = round((time.perf_counter() - start) * 1000.0, 2)
        self.event_bus.emit_activity(
            ActivityEvent(
                agent_name=agent_name,
                connection_name=conn.name,
                db_type=conn.db_type,
                database=database,
                action="metadata",
                request_payload=f"list_tables(database={database!r}, schema={schema!r})",
                response_payload=json.dumps(tables, default=str),
                status="ok",
                duration_ms=elapsed,
            )
        )
        return tables

    async def describe_table(
        self,
        agent_name: str,
        connection_name: str,
        database: str,
        table: str,
        schema: str | None = None,
    ) -> list[dict[str, Any]]:
        """Describe columns/fields for a table or collection in an authorized database."""
        conn, grant = self._require_grant(agent_name, connection_name)
        decision = self.policy.check_database_access(grant, database)
        if not decision.allowed:
            self._emit_blocked(
                agent_name, conn, database, f"describe_table({database}.{table})", decision.reason
            )
            raise AccessDeniedError(decision.reason)

        start = time.perf_counter()
        adapter = self._adapter_for(conn)
        try:
            cols = await anyio.to_thread.run_sync(adapter.describe_table, database, table, schema)
        except Exception as exc:
            self._emit_error(
                agent_name,
                conn,
                database,
                "metadata",
                f"describe_table({database}.{table})",
                exc,
                start,
            )
            raise

        elapsed = round((time.perf_counter() - start) * 1000.0, 2)
        self.event_bus.emit_activity(
            ActivityEvent(
                agent_name=agent_name,
                connection_name=conn.name,
                db_type=conn.db_type,
                database=database,
                action="metadata",
                request_payload=(
                    f"describe_table(database={database!r}, table={table!r}, schema={schema!r})"
                ),
                response_payload=json.dumps(cols, default=str),
                status="ok",
                duration_ms=elapsed,
            )
        )
        return cols

    async def execute_query(
        self,
        agent_name: str,
        connection_name: str,
        database: str,
        query: str,
        max_rows: int | None = None,
    ) -> QueryResult:
        """Validate SQL against policy and execute it on the target database."""
        conn, grant = self._require_grant(agent_name, connection_name)
        decision = self.policy.check_sql(grant, database, query)
        if not decision.allowed:
            self._emit_blocked(agent_name, conn, database, query, decision.reason)
            raise AccessDeniedError(decision.reason)

        row_limit = max_rows or self.config.max_rows
        start = time.perf_counter()
        adapter = self._adapter_for(conn)
        try:
            result = await anyio.to_thread.run_sync(
                adapter.execute_query, database, query, row_limit
            )
        except Exception as exc:
            self._emit_error(agent_name, conn, database, "query", query, exc, start)
            raise

        self.event_bus.emit_activity(
            ActivityEvent(
                agent_name=agent_name,
                connection_name=conn.name,
                db_type=conn.db_type,
                database=database,
                action="query",
                request_payload=query,
                response_payload=result.model_dump_json(exclude_none=True),
                status="ok",
                duration_ms=result.execution_ms,
            )
        )
        return result

    async def execute_mongodb_operation(
        self,
        agent_name: str,
        connection_name: str,
        database: str,
        operation: str,
        collection: str | None = None,
        payload: dict[str, Any] | None = None,
        max_rows: int | None = None,
    ) -> QueryResult:
        """Validate and execute a MongoDB operation."""
        conn, grant = self._require_grant(agent_name, connection_name)
        if conn.db_type != DatabaseType.MONGODB:
            raise ValueError(
                f"Connection '{conn.name}' is {conn.db_type.display_name}, not MongoDB."
            )

        req_str = json.dumps(
            {"operation": operation, "collection": collection, "payload": payload or {}},
            default=str,
        )
        decision = self.policy.check_mongodb(grant, database, operation)
        if not decision.allowed:
            self._emit_blocked(agent_name, conn, database, req_str, decision.reason)
            raise AccessDeniedError(decision.reason)

        row_limit = max_rows or self.config.max_rows
        start = time.perf_counter()
        adapter = self._adapter_for(conn)
        try:
            result = await anyio.to_thread.run_sync(
                adapter.execute_mongodb_operation,
                database,
                collection,
                operation,
                payload,
                row_limit,
            )
        except Exception as exc:
            self._emit_error(agent_name, conn, database, "mongodb_op", req_str, exc, start)
            raise

        self.event_bus.emit_activity(
            ActivityEvent(
                agent_name=agent_name,
                connection_name=conn.name,
                db_type=conn.db_type,
                database=database,
                action="mongodb_op",
                request_payload=req_str,
                response_payload=result.model_dump_json(exclude_none=True),
                status="ok",
                duration_ms=result.execution_ms,
            )
        )
        return result

    def revoke_access(self, agent_name: str, connection_name: str) -> dict[str, Any]:
        """Revoke an agent's active grant for a connection."""
        conn = self._resolve_connection(connection_name)
        revoked = self.access_manager.revoke_agent_connection(agent_name, conn.id)
        if revoked is None:
            return {"revoked": False, "message": "No active grant found."}

        self.event_bus.emit_activity(
            ActivityEvent(
                agent_name=agent_name,
                connection_name=conn.name,
                db_type=conn.db_type,
                action="access_revoked",
                request_payload=f"Revoke access on {conn.name}",
                response_payload="Access revoked.",
                status="ok",
            )
        )
        return {"revoked": True, "connection": conn.name, "agent": agent_name}

    def _emit_blocked(
        self,
        agent_name: str,
        conn: ConnectionConfig,
        database: str | None,
        request_payload: str,
        reason: str,
    ) -> None:
        self.event_bus.emit_activity(
            ActivityEvent(
                agent_name=agent_name,
                connection_name=conn.name,
                db_type=conn.db_type,
                database=database,
                action="blocked",
                request_payload=request_payload,
                response_payload=f"BLOCKED: {reason}",
                status="blocked",
            )
        )

    def _emit_error(
        self,
        agent_name: str,
        conn: ConnectionConfig,
        database: str | None,
        action: str,
        request_payload: str,
        exc: Exception,
        start: float,
    ) -> None:
        elapsed = round((time.perf_counter() - start) * 1000.0, 2)
        self.event_bus.emit_activity(
            ActivityEvent(
                agent_name=agent_name,
                connection_name=conn.name,
                db_type=conn.db_type,
                database=database,
                action=action,  # type: ignore[arg-type]
                request_payload=request_payload,
                response_payload=f"ERROR: {exc}",
                status="error",
                duration_ms=elapsed,
            )
        )

    @staticmethod
    def _format_grant_response(grant: AccessGrant, reused: bool) -> dict[str, Any]:
        return {
            "granted": True,
            "reused": reused,
            "grant_id": grant.grant_id,
            "agent_name": grant.agent_name,
            "connection": grant.connection_name,
            "db_type": grant.db_type.value,
            "access_level": grant.access_level.value,
            "allowed_databases": (
                ["* (all databases)"]
                if grant.access_level == AccessLevel.ALL
                else grant.allowed_databases
            ),
            "allowed_permissions": (
                ["* (all permissions)"]
                if grant.access_level == AccessLevel.ALL
                else [p.value for p in grant.allowed_permissions]
            ),
        }
