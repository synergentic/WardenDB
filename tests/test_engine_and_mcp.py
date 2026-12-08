"""End-to-end integration tests for WardenEngine, FastAPI Web API, and MCP 2.x Streamable HTTP."""

from __future__ import annotations

import json
import socket
from pathlib import Path

import anyio
import httpx
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from wardendb.config import AppConfig
from wardendb.core.engine import WardenEngine
from wardendb.core.store import ConnectionStore
from wardendb.mcp_server.runner import ServerThread
from wardendb.models import AccessLevel, ApprovalDecision, Permission
from wardendb.security.credentials import CredentialStore


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture()
def running_server(tmp_path: Path):
    port = _free_port()
    cfg = AppConfig(host="127.0.0.1", port=port, config_dir=tmp_path, headless=True)
    store = ConnectionStore(
        tmp_path, credential_store=CredentialStore(tmp_path, force_file_backend=True)
    )
    store.create_demo_sqlite_connection("demo-sqlite")
    engine = WardenEngine(config=cfg, store=store)
    server = ServerThread(engine, cfg)
    server.start()
    try:
        yield cfg, engine
    finally:
        server.stop()


async def test_mcp_streamable_http_full_approval_and_query_flow(running_server) -> None:
    cfg, engine = running_server

    async def _approve_first_request_limited() -> None:
        while True:
            pending = engine.access_manager.list_pending_requests()
            if pending:
                req = pending[0]
                engine.access_manager.resolve_approval(
                    req.request_id,
                    ApprovalDecision(
                        access_level=AccessLevel.LIMITED,
                        allowed_databases=["sales"],
                        allowed_permissions=[Permission.SELECT],
                    ),
                )
                return
            await anyio.sleep(0.05)

    async with streamable_http_client(cfg.mcp_url) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            conns_res = await session.call_tool("list_connections", {})
            conns_data = json.loads(conns_res.content[0].text)
            assert conns_data["connections"][0]["name"] == "demo-sqlite"

            async with anyio.create_task_group() as tg:
                tg.start_soon(_approve_first_request_limited)
                grant_res = await session.call_tool(
                    "request_access",
                    {
                        "connection_name": "demo-sqlite",
                        "agent_name": "Gemini",
                        "reason": "Inspect sales rows",
                    },
                )

            grant_data = json.loads(grant_res.content[0].text)
            assert grant_data["granted"] is True
            assert grant_data["access_level"] == "limited"
            assert grant_data["allowed_databases"] == ["sales"]

            # List databases only returns owner-approved DBs
            dbs_res = await session.call_tool(
                "list_databases",
                {"connection_name": "demo-sqlite", "agent_name": "Gemini"},
            )
            assert json.loads(dbs_res.content[0].text)["databases"] == ["sales"]

            # List tables + describe
            tbls_res = await session.call_tool(
                "list_tables",
                {"connection_name": "demo-sqlite", "database": "sales", "agent_name": "Gemini"},
            )
            table_names = [t["name"] for t in json.loads(tbls_res.content[0].text)["tables"]]
            assert "customers" in table_names

            # Allowed SELECT query succeeds
            q_res = await session.call_tool(
                "execute_query",
                {
                    "connection_name": "demo-sqlite",
                    "database": "sales",
                    "query": "SELECT name, tier FROM customers ORDER BY id",
                    "agent_name": "Gemini",
                },
            )
            q_data = json.loads(q_res.content[0].text)
            assert q_data["row_count"] == 3
            assert q_data["rows"][0] == ["Ada Lovelace", "enterprise"]

            # Disallowed DELETE query is blocked by policy
            del_res = await session.call_tool(
                "execute_query",
                {
                    "connection_name": "demo-sqlite",
                    "database": "sales",
                    "query": "DELETE FROM customers",
                    "agent_name": "Gemini",
                },
            )
            assert del_res.is_error is True
            assert "DELETE" in del_res.content[0].text

            # Disallowed database 'analytics' is blocked by policy
            other_db_res = await session.call_tool(
                "execute_query",
                {
                    "connection_name": "demo-sqlite",
                    "database": "analytics",
                    "query": "SELECT * FROM daily_metrics",
                    "agent_name": "Gemini",
                },
            )
            assert other_db_res.is_error is True

            # Revoke access
            rev_res = await session.call_tool(
                "revoke_my_access",
                {"connection_name": "demo-sqlite", "agent_name": "Gemini"},
            )
            assert json.loads(rev_res.content[0].text)["revoked"] is True

    events = engine.event_bus.recent_activity(50)
    actions = [e.action for e in events]
    assert "access_request" in actions
    assert "access_granted" in actions
    assert "query" in actions
    assert "blocked" in actions
    assert "access_revoked" in actions


async def test_web_api_endpoints_and_no_mcp_redirect(running_server) -> None:
    cfg, _engine = running_server
    async with httpx.AsyncClient(base_url=cfg.base_url) as client:
        html_res = await client.get("/")
        assert html_res.status_code == 200
        assert "WardenDB" in html_res.text

        health = await client.get("/api/health")
        assert health.status_code == 200
        health_data = health.json()
        assert health_data["status"] == "ok"
        assert "display_version" in health_data
        assert health_data["version_info"]["channel"] in ("dev", "beta", "main")

        status_res = await client.get("/api/status")
        assert status_res.status_code == 200
        assert "display_version" in status_res.json()
        assert "version_info" in status_res.json()

        conns = await client.get("/api/connections")
        assert conns.status_code == 200
        assert len(conns.json()["connections"]) == 1

        perms = await client.get("/api/permissions/snowflake")
        assert perms.status_code == 200
        codes = [p["code"] for p in perms.json()["permissions"]]
        assert "CREATE_SCHEMA" in codes

        # Verify POST /mcp does NOT return a 307 trailing-slash redirect
        mcp_probe = await client.post(
            "/mcp",
            headers={"Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            follow_redirects=False,
        )
        assert mcp_probe.status_code not in (301, 302, 307, 308)
