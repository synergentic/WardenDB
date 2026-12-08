"""FastAPI + MCP 2.x Streamable HTTP application and REST/SSE API."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from wardendb import DISPLAY_VERSION, __version__, get_version_info
from wardendb.config import AppConfig
from wardendb.core.engine import WardenEngine
from wardendb.mcp_server.server import create_mcp_server
from wardendb.models import (
    AccessLevel,
    ApprovalDecision,
    ConnectionConfig,
    ConnectionSecret,
    DatabaseType,
    Permission,
)
from wardendb.security.importers import discover_local_imports
from wardendb.security.policy import get_permissions_for_db_type
from wardendb.web.ui import WEB_DASHBOARD_HTML


class ConnectionPayload(BaseModel):
    """REST payload for creating/updating a connection."""

    name: str
    db_type: DatabaseType
    host: str | None = None
    port: int | None = None
    username: str | None = None
    account: str | None = None
    warehouse: str | None = None
    role: str | None = None
    authenticator: str | None = None
    database: str | None = None
    uri: str | None = None
    password: str | None = None
    private_key_path: str | None = None
    private_key_passphrase: str | None = None
    keep_alive: bool = True
    auto_renew_prompt: bool = True


class DismissRenewalPayload(BaseModel):
    """REST payload for dismissing or snoozing a renewal notification."""

    snooze_minutes: int = 0


class ApprovalResolvePayload(BaseModel):
    """REST payload for resolving a pending access request."""

    access_level: AccessLevel
    allowed_databases: list[str] = Field(default_factory=list)
    allowed_permissions: list[Permission] = Field(default_factory=list)


class GrantUpdatePayload(BaseModel):
    """REST payload for updating an existing grant."""

    access_level: AccessLevel
    allowed_databases: list[str] = Field(default_factory=list)
    allowed_permissions: list[Permission] = Field(default_factory=list)


def create_http_app(engine: WardenEngine, config: AppConfig | None = None) -> FastAPI:
    """Create the combined FastAPI (Web UI + REST/SSE) and MCP Streamable HTTP app."""
    cfg = config or engine.config
    mcp_server = create_mcp_server(engine)
    mcp_starlette = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        host=cfg.host,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        engine.start_health_monitor()
        try:
            async with mcp_server.session_manager.run():
                yield
        finally:
            engine.shutdown()

    app = FastAPI(title="WardenDB", version=__version__, lifespan=lifespan)

    @app.get("/", response_class=HTMLResponse)
    async def dashboard() -> HTMLResponse:
        return HTMLResponse(WEB_DASHBOARD_HTML)

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        info = get_version_info()
        expired = [h.model_dump(mode="json") for h in engine.health_manager.list_expired()]
        return {
            "status": "ok",
            "version": info.pep440,
            "display_version": info.display,
            "version_info": info.to_dict(),
            "active": engine.access_manager.get_active_summary(),
            "expired_connections": expired,
        }

    @app.get("/api/status")
    async def get_status() -> dict[str, Any]:
        grants = [
            {
                **g.model_dump(mode="json"),
                "db_type_label": g.db_type.display_name,
            }
            for g in engine.access_manager.list_grants()
        ]
        pending = [
            {
                **req.model_dump(mode="json"),
                "db_type_label": req.db_type.display_name,
            }
            for req in engine.access_manager.list_pending_requests()
        ]
        info = get_version_info()
        health_list = [h.model_dump(mode="json") for h in engine.get_connection_health()]
        expired = [h for h in health_list if h["status"] == "expired"]
        return {
            "grants": grants,
            "pending": pending,
            "connection_health": health_list,
            "expired_connections": expired,
            "mcp_url": cfg.mcp_url,
            "headless": cfg.headless,
            "version": info.pep440,
            "display_version": DISPLAY_VERSION,
            "version_info": info.to_dict(),
        }

    @app.get("/api/permissions/{db_type}")
    async def get_permissions(db_type: DatabaseType) -> dict[str, Any]:
        return {
            "db_type": db_type.value,
            "permissions": [
                p.model_dump(mode="json") for p in get_permissions_for_db_type(db_type)
            ],
        }

    @app.get("/api/connections")
    async def list_connections() -> dict[str, Any]:
        health_map = {
            h.connection_id: h.model_dump(mode="json")
            for h in engine.get_connection_health()
        }
        return {
            "connections": [
                {
                    **c.model_dump(mode="json"),
                    "health": health_map.get(c.id),
                }
                for c in engine.store.list_connections()
            ]
        }

    @app.post("/api/connections")
    async def create_connection(payload: ConnectionPayload) -> dict[str, Any]:
        cfg_obj = ConnectionConfig(
            name=payload.name.strip(),
            db_type=payload.db_type,
            host=payload.host,
            port=payload.port,
            username=payload.username,
            account=payload.account,
            warehouse=payload.warehouse,
            role=payload.role,
            authenticator=payload.authenticator,
            database=payload.database,
            uri=None,  # store URI in encrypted secret if provided
            keep_alive=payload.keep_alive,
            auto_renew_prompt=payload.auto_renew_prompt,
        )
        secret = ConnectionSecret(
            password=payload.password,
            private_key_path=payload.private_key_path,
            private_key_passphrase=payload.private_key_passphrase,
            uri=payload.uri,
        )
        try:
            saved = engine.store.upsert(cfg_obj, secret)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"connection": saved.model_dump(mode="json")}

    @app.put("/api/connections/{connection_id}")
    async def update_connection(connection_id: str, payload: ConnectionPayload) -> dict[str, Any]:
        existing = engine.store.get_by_id(connection_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Connection not found.")
        cfg_obj = existing.model_copy(
            update={
                "name": payload.name.strip(),
                "db_type": payload.db_type,
                "host": payload.host,
                "port": payload.port,
                "username": payload.username,
                "account": payload.account,
                "warehouse": payload.warehouse,
                "role": payload.role,
                "authenticator": payload.authenticator,
                "database": payload.database,
                "keep_alive": payload.keep_alive,
                "auto_renew_prompt": payload.auto_renew_prompt,
            }
        )
        secret = ConnectionSecret(
            password=payload.password,
            private_key_path=payload.private_key_path,
            private_key_passphrase=payload.private_key_passphrase,
            uri=payload.uri,
        )
        try:
            saved = engine.store.upsert(cfg_obj, secret)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"connection": saved.model_dump(mode="json")}

    @app.delete("/api/connections/{connection_id}")
    async def delete_connection(connection_id: str) -> dict[str, Any]:
        deleted = engine.store.delete(connection_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Connection not found.")
        engine.health_manager.remove(connection_id)
        return {"deleted": True}

    @app.post("/api/connections/{connection_id}/test")
    async def test_connection(connection_id: str) -> dict[str, Any]:
        ok, msg = await engine.test_connection(connection_id)
        return {"ok": ok, "message": msg}

    @app.post("/api/connections/{connection_id}/renew")
    async def renew_connection(connection_id: str) -> dict[str, Any]:
        ok, msg = await engine.renew_connection(connection_id)
        return {"ok": ok, "message": msg}

    @app.post("/api/connections/{connection_id}/dismiss-renewal")
    async def dismiss_renewal(
        connection_id: str, payload: DismissRenewalPayload | None = None
    ) -> dict[str, Any]:
        snooze = payload.snooze_minutes if payload else 0
        engine.dismiss_renewal(connection_id, snooze_minutes=snooze)
        return {"dismissed": True}

    @app.get("/api/connections/{connection_id}/databases")
    async def connection_databases(connection_id: str) -> dict[str, Any]:
        dbs = await engine.fetch_connection_databases(connection_id)
        return {"databases": dbs}

    @app.post("/api/connections/import")
    async def import_connections() -> dict[str, Any]:
        discovered = discover_local_imports()
        imported: list[dict[str, Any]] = []
        for source, entries in discovered.items():
            for conn, secret in entries:
                if engine.store.get_by_name(conn.name) is not None:
                    continue
                saved = engine.store.upsert(conn, secret)
                imported.append(
                    {"source": source, "name": saved.name, "db_type": saved.db_type.value}
                )
        return {"imported": imported}

    @app.post("/api/connections/demo-sqlite")
    async def create_demo_sqlite() -> dict[str, Any]:
        saved = engine.store.create_demo_sqlite_connection()
        return {"connection": saved.model_dump(mode="json")}

    @app.get("/api/approvals")
    async def list_approvals() -> dict[str, Any]:
        return {
            "pending": [
                req.model_dump(mode="json") for req in engine.access_manager.list_pending_requests()
            ]
        }

    @app.post("/api/approvals/{request_id}/resolve")
    async def resolve_approval(request_id: str, payload: ApprovalResolvePayload) -> dict[str, Any]:
        grant = engine.access_manager.resolve_approval(
            request_id,
            ApprovalDecision(
                access_level=payload.access_level,
                allowed_databases=payload.allowed_databases,
                allowed_permissions=payload.allowed_permissions,
            ),
        )
        return {
            "resolved": True,
            "grant": grant.model_dump(mode="json") if grant else None,
        }

    @app.get("/api/grants")
    async def list_grants() -> dict[str, Any]:
        return {"grants": [g.model_dump(mode="json") for g in engine.access_manager.list_grants()]}

    @app.put("/api/grants/{grant_id}")
    async def update_grant(grant_id: str, payload: GrantUpdatePayload) -> dict[str, Any]:
        updated = engine.access_manager.update_grant(
            grant_id,
            payload.access_level,
            payload.allowed_databases,
            payload.allowed_permissions,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Grant not found.")
        return {"grant": updated.model_dump(mode="json")}

    @app.delete("/api/grants/{grant_id}")
    async def revoke_grant(grant_id: str) -> dict[str, Any]:
        revoked = engine.access_manager.revoke_grant(grant_id)
        if revoked is None:
            raise HTTPException(status_code=404, detail="Grant not found.")
        return {"revoked": True}

    @app.get("/api/activity")
    async def get_activity(limit: int = 200) -> dict[str, Any]:
        events = engine.event_bus.recent_activity(limit=limit)
        return {"events": [e.model_dump(mode="json") for e in events]}

    @app.get("/api/events")
    async def sse_events(request: Request) -> StreamingResponse:
        queue, unsub = engine.event_bus.subscribe_async()

        async def _stream():
            try:
                yield "event: connected\ndata: {}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                        yield f"event: {msg.event_type}\ndata: {json.dumps(msg.payload)}\n\n"
                    except TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                unsub()

        return StreamingResponse(_stream(), media_type="text/event-stream")

    # Attach the exact MCP /mcp route directly on FastAPI's router to avoid 307 redirects.
    app.router.routes.extend(mcp_starlette.routes)
    return app
