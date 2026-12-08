"""Tests for Snowflake Okta SSO session pooling, expiration detection, and renewal."""

from __future__ import annotations

import socket
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import anyio
import httpx
import pytest

from wardendb.adapters import SessionExpiredError
from wardendb.adapters.snowflake_adapter import SnowflakeAdapter, clear_snowflake_pool
from wardendb.config import AppConfig
from wardendb.core.engine import WardenEngine
from wardendb.core.store import ConnectionStore
from wardendb.mcp_server.runner import ServerThread
from wardendb.models import (
    AccessLevel,
    ApprovalDecision,
    ConnectionConfig,
    ConnectionSecret,
    DatabaseType,
    Permission,
)
from wardendb.security.credentials import CredentialStore


class _FakeSnowflakeExpiredError(Exception):
    def __init__(self, msg: str, errno: int | None = None) -> None:
        super().__init__(msg)
        self.errno = errno


@pytest.fixture(autouse=True)
def _clean_sf_pool():
    clear_snowflake_pool()
    yield
    clear_snowflake_pool()


def test_snowflake_persistent_session_and_expiry_detection(monkeypatch) -> None:
    call_count = {"connect": 0, "exec": 0}
    connect_kwargs: list[dict] = []

    def _fake_connect(**kwargs):
        call_count["connect"] += 1
        connect_kwargs.append(kwargs)
        cur = MagicMock()

        def _exec(sql: str):
            call_count["exec"] += 1
            if "SELECT 1" in sql and call_count["connect"] == 1 and call_count["exec"] >= 4:
                raise _FakeSnowflakeExpiredError("Authentication token has expired", errno=390114)
            if "FAIL_EXPIRED" in sql:
                raise _FakeSnowflakeExpiredError("Session no longer exists", errno=390111)

        cur.execute.side_effect = _exec
        cur.description = [("VAL",)]
        cur.fetchmany.return_value = [(42,)]
        cur.fetchone.return_value = ("8.40.0",)

        conn = MagicMock()
        conn.is_closed.return_value = False
        conn.cursor.return_value.__enter__.return_value = cur
        return conn

    fake_sf_mod = SimpleNamespace(connect=_fake_connect)
    monkeypatch.setitem(sys.modules, "snowflake", SimpleNamespace(connector=fake_sf_mod))
    monkeypatch.setitem(sys.modules, "snowflake.connector", fake_sf_mod)

    cfg = ConnectionConfig(
        name="okta-sf",
        db_type=DatabaseType.SNOWFLAKE,
        account="org-acct",
        username="juan",
        authenticator="externalbrowser",
        keep_alive=True,
    )
    adapter = SnowflakeAdapter(cfg, ConnectionSecret())

    # Two queries reuse the exact same persistent connection
    res1 = adapter.execute_query("ANALYTICS", "SELECT 42 AS VAL")
    res2 = adapter.execute_query("ANALYTICS", "SELECT 42 AS VAL")
    assert res1.rows == [[42]]
    assert res2.rows == [[42]]
    assert call_count["connect"] == 1
    assert connect_kwargs[0]["client_session_keep_alive"] is True
    assert connect_kwargs[0]["client_store_temporary_credential"] is True
    assert connect_kwargs[0]["authenticator"] == "externalbrowser"
    assert adapter.has_open_session() is True

    # Ping detects expiry without opening a new connection
    ok, msg = adapter.ping_open_session()
    assert ok is False
    assert "expired" in msg.lower()
    assert adapter.has_open_session() is False
    assert call_count["connect"] == 1

    # Renewal opens a fresh session
    ok_r, _ = adapter.renew_session()
    assert ok_r is True
    assert call_count["connect"] == 2
    assert adapter.has_open_session() is True

    # Expired query raises SessionExpiredError and evicts dead session
    with pytest.raises(SessionExpiredError):
        adapter.execute_query("ANALYTICS", "SELECT FAIL_EXPIRED")
    assert adapter.has_open_session() is False


async def test_engine_pauses_notifies_and_retries_after_sso_renewal(
    tmp_path: Path, monkeypatch
) -> None:
    session_state = {"expired": False, "connects": 0}

    def _fake_connect(**_kwargs):
        session_state["connects"] += 1
        cur = MagicMock()

        def _exec(sql: str):
            if "SELECT" in sql and "CURRENT_VERSION" not in sql and session_state["expired"]:
                raise _FakeSnowflakeExpiredError(
                    "Authentication token has expired. The user must authenticate again.",
                    errno=390114,
                )

        cur.execute.side_effect = _exec
        cur.description = [("ROW_COUNT",)]
        cur.fetchmany.return_value = [(99,)]
        cur.fetchone.return_value = ("8.40.0",)

        conn = MagicMock()
        conn.is_closed.return_value = False
        conn.cursor.return_value.__enter__.return_value = cur
        return conn

    fake_sf_mod = SimpleNamespace(connect=_fake_connect)
    monkeypatch.setitem(sys.modules, "snowflake", SimpleNamespace(connector=fake_sf_mod))
    monkeypatch.setitem(sys.modules, "snowflake.connector", fake_sf_mod)

    cfg = AppConfig(
        config_dir=tmp_path,
        health_check_interval_seconds=0,
        renewal_timeout_seconds=10.0,
    )
    store = ConnectionStore(
        tmp_path, credential_store=CredentialStore(tmp_path, force_file_backend=True)
    )
    sf_conn = store.upsert(
        ConnectionConfig(
            name="work-sf",
            db_type=DatabaseType.SNOWFLAKE,
            account="work-acct",
            username="juan",
            authenticator="externalbrowser",
            keep_alive=True,
            auto_renew_prompt=True,
        )
    )
    engine = WardenEngine(config=cfg, store=store)
    req, _ = engine.access_manager.request_approval("Gemini", sf_conn, ["PROD"])
    engine.access_manager.resolve_approval(
        req.request_id,
        ApprovalDecision(
            access_level=AccessLevel.LIMITED,
            allowed_databases=["PROD"],
            allowed_permissions=[Permission.SELECT],
        ),
    )

    # Establish live session, then simulate Okta SSO expiry
    ok, _ = await engine.test_connection(sf_conn.id)
    assert ok is True
    session_state["expired"] = True

    events_seen: list[str] = []
    engine.event_bus.subscribe_sync(lambda m: events_seen.append(m.event_type))

    async def _owner_renews_when_notified() -> None:
        while not engine.health_manager.list_expired():
            await anyio.sleep(0.05)
        session_state["expired"] = False
        renewed_ok, _ = await engine.renew_connection(sf_conn.id)
        assert renewed_ok is True

    async with anyio.create_task_group() as tg:
        tg.start_soon(_owner_renews_when_notified)
        result = await engine.execute_query("Gemini", "work-sf", "PROD", "SELECT 99 AS ROW_COUNT")

    assert result.rows == [[99]]
    assert "connection_expired" in events_seen
    assert "connection_renewed" in events_seen
    assert engine.health_manager.list_expired() == []


async def test_proactive_health_check_and_rest_renewal_endpoints(
    tmp_path: Path, monkeypatch
) -> None:
    session_state = {"ping_ok": True}

    def _fake_connect(**_kwargs):
        cur = MagicMock()

        def _exec(sql: str):
            if "SELECT 1" in sql and not session_state["ping_ok"]:
                raise _FakeSnowflakeExpiredError("Authentication token has expired", errno=390114)

        cur.execute.side_effect = _exec
        cur.fetchone.return_value = ("8.40.0",)
        conn = MagicMock()
        conn.is_closed.return_value = False
        conn.cursor.return_value.__enter__.return_value = cur
        return conn

    fake_sf_mod = SimpleNamespace(connect=_fake_connect)
    monkeypatch.setitem(sys.modules, "snowflake", SimpleNamespace(connector=fake_sf_mod))
    monkeypatch.setitem(sys.modules, "snowflake.connector", fake_sf_mod)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])

    cfg = AppConfig(
        host="127.0.0.1",
        port=port,
        config_dir=tmp_path,
        headless=True,
        health_check_interval_seconds=0,
    )
    store = ConnectionStore(
        tmp_path, credential_store=CredentialStore(tmp_path, force_file_backend=True)
    )
    sf_conn = store.upsert(
        ConnectionConfig(
            name="work-sf",
            db_type=DatabaseType.SNOWFLAKE,
            account="work-acct",
            username="juan",
            authenticator="externalbrowser",
        )
    )
    engine = WardenEngine(config=cfg, store=store)
    server = ServerThread(engine, cfg)
    server.start()
    try:
        # Before opening a session, proactive check does NOT trigger connect()
        engine.check_open_connections_once()
        assert engine.health_manager.list_expired() == []

        # Open a session, then expire it proactively
        assert (await engine.test_connection(sf_conn.id))[0] is True
        session_state["ping_ok"] = False
        engine.check_open_connections_once()
        assert len(engine.health_manager.list_expired()) == 1

        async with httpx.AsyncClient(base_url=cfg.base_url) as client:
            status_res = await client.get("/api/status")
            assert status_res.status_code == 200
            assert len(status_res.json()["expired_connections"]) == 1

            session_state["ping_ok"] = True
            renew_res = await client.post(f"/api/connections/{sf_conn.id}/renew")
            assert renew_res.status_code == 200
            assert renew_res.json()["ok"] is True

            status_after = await client.get("/api/status")
            assert status_after.json()["expired_connections"] == []
    finally:
        server.stop()
