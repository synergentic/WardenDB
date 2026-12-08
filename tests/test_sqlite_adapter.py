"""Tests for SQLiteAdapter in single-file and multi-file directory modes."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from wardendb.adapters.sqlite_adapter import SQLiteAdapter
from wardendb.models import ConnectionConfig, ConnectionSecret, DatabaseType


def test_single_file_sqlite_adapter(tmp_path: Path) -> None:
    db_file = tmp_path / "app.db"
    with sqlite3.connect(db_file) as conn:
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        conn.execute("INSERT INTO users (name) VALUES ('Alice'), ('Bob'), ('Charlie')")

    cfg = ConnectionConfig(name="local", db_type=DatabaseType.SQLITE, database=str(db_file))
    adapter = SQLiteAdapter(cfg, ConnectionSecret())

    ok, _ = adapter.test_connection()
    assert ok is True
    assert "main" in adapter.list_databases()

    tables = adapter.list_tables("main")
    assert [t["name"] for t in tables] == ["users"]

    cols = adapter.describe_table("main", "users")
    assert [c["column"] for c in cols] == ["id", "name"]

    res = adapter.execute_query("main", "SELECT id, name FROM users ORDER BY id", max_rows=2)
    assert res.columns == ["id", "name"]
    assert res.row_count == 2
    assert res.truncated is True
    assert res.rows == [[1, "Alice"], [2, "Bob"]]

    ins = adapter.execute_query("main", "INSERT INTO users (name) VALUES ('Dana')")
    assert ins.affected_rows == 1


def test_directory_mode_sqlite_adapter(tmp_path: Path) -> None:
    for db_name in ("alpha", "beta"):
        with sqlite3.connect(tmp_path / f"{db_name}.db") as conn:
            conn.execute(f"CREATE TABLE {db_name}_items (id INTEGER PRIMARY KEY, val TEXT)")
            conn.execute(f"INSERT INTO {db_name}_items (val) VALUES ('{db_name}-1')")

    cfg = ConnectionConfig(name="dir", db_type=DatabaseType.SQLITE, database=str(tmp_path))
    adapter = SQLiteAdapter(cfg, ConnectionSecret())

    assert adapter.list_databases() == ["alpha", "beta"]
    assert [t["name"] for t in adapter.list_tables("alpha")] == ["alpha_items"]
    res = adapter.execute_query("beta", "SELECT val FROM beta_items")
    assert res.rows == [["beta-1"]]
