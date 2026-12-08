"""Unit tests for adapter factory, value serialization, and mocked engine adapters."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

from wardendb.adapters import create_adapter, serialize_value
from wardendb.models import ConnectionConfig, ConnectionSecret, DatabaseType


def test_serialize_value_handles_special_types() -> None:
    dt = datetime(2026, 12, 7, 12, 30, tzinfo=timezone.utc)
    assert serialize_value(dt) == "2026-12-07T12:30:00+00:00"
    assert serialize_value(Decimal("12.50")) == 12.5
    assert serialize_value(Decimal("42")) == 42
    assert serialize_value(b"hello") == "hello"


def test_factory_returns_expected_adapter_classes() -> None:
    for db_type in DatabaseType:
        adapter = create_adapter(
            ConnectionConfig(name=f"c-{db_type.value}", db_type=db_type),
            ConnectionSecret(),
        )
        assert adapter.config.db_type == db_type


def test_postgres_adapter_mocked(monkeypatch) -> None:
    mock_cur = MagicMock()
    mock_cur.fetchall.return_value = [("app_db",), ("analytics",)]
    mock_cur.description = [SimpleNamespace(name="id")]
    mock_cur.fetchmany.return_value = [(1,), (2,)]
    mock_conn = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur

    fake_psycopg = SimpleNamespace(connect=MagicMock(return_value=mock_conn))
    monkeypatch.setitem(sys.modules, "psycopg", fake_psycopg)

    adapter = create_adapter(
        ConnectionConfig(name="pg", db_type=DatabaseType.POSTGRESQL, host="db.local", username="u"),
        ConnectionSecret(password="pw"),
    )
    assert adapter.list_databases() == ["app_db", "analytics"]
    res = adapter.execute_query("app_db", "SELECT 1 AS id")
    assert res.columns == ["id"]
    assert res.rows == [[1], [2]]


def test_mysql_adapter_mocked(monkeypatch) -> None:
    mock_cur = MagicMock()
    mock_cur.fetchall.return_value = [("shop",), ("metrics",)]
    mock_conn = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur

    fake_pymysql = SimpleNamespace(connect=MagicMock(return_value=mock_conn))
    monkeypatch.setitem(sys.modules, "pymysql", fake_pymysql)

    adapter = create_adapter(
        ConnectionConfig(name="my", db_type=DatabaseType.MYSQL, host="localhost", username="root"),
        ConnectionSecret(password="pw"),
    )
    assert adapter.list_databases() == ["shop", "metrics"]


def test_snowflake_adapter_mocked(monkeypatch) -> None:
    mock_cur = MagicMock()
    mock_cur.description = [("created_on",), ("name",)]
    mock_cur.fetchall.return_value = [("2026-01-01", "PROD_WH"), ("2026-01-02", "SANDBOX")]
    mock_conn = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur

    fake_sf_mod = SimpleNamespace(connect=MagicMock(return_value=mock_conn))
    fake_sf_pkg = SimpleNamespace(connector=fake_sf_mod)
    monkeypatch.setitem(sys.modules, "snowflake", fake_sf_pkg)
    monkeypatch.setitem(sys.modules, "snowflake.connector", fake_sf_mod)

    adapter = create_adapter(
        ConnectionConfig(name="xyz", db_type=DatabaseType.SNOWFLAKE, account="acct", username="u"),
        ConnectionSecret(password="pw"),
    )
    assert adapter.list_databases() == ["PROD_WH", "SANDBOX"]


def test_mssql_adapter_mocked(monkeypatch) -> None:
    mock_cur = MagicMock()
    mock_cur.fetchall.return_value = [("master",), ("erp",)]
    mock_conn = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur

    fake_pymssql = SimpleNamespace(connect=MagicMock(return_value=mock_conn))
    monkeypatch.setitem(sys.modules, "pymssql", fake_pymssql)

    adapter = create_adapter(
        ConnectionConfig(
            name="sqlsrv", db_type=DatabaseType.MSSQL, host="mssql.local", username="sa"
        ),
        ConnectionSecret(password="pw"),
    )
    assert adapter.list_databases() == ["master", "erp"]


def test_mongodb_adapter_mocked(monkeypatch) -> None:
    mock_coll = MagicMock()
    mock_coll.find.return_value.limit.return_value = [{"_id": "1", "sku": "A1"}]
    mock_db = MagicMock()
    mock_db.list_collection_names.return_value = ["products"]
    mock_db.__getitem__.return_value = mock_coll

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.list_database_names.return_value = ["store", "admin"]
    mock_client.__getitem__.return_value = mock_db

    fake_pymongo = SimpleNamespace(MongoClient=MagicMock(return_value=mock_client))
    monkeypatch.setitem(sys.modules, "pymongo", fake_pymongo)

    adapter = create_adapter(
        ConnectionConfig(name="mongo", db_type=DatabaseType.MONGODB, host="localhost"),
        ConnectionSecret(),
    )
    assert adapter.list_databases() == ["admin", "store"]
    res = adapter.execute_mongodb_operation("store", "products", "find", {"filter": {}})
    assert res.documents == [{"_id": "1", "sku": "A1"}]
