"""SQLite database adapter supporting single files and multi-file directories."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

from wardendb.adapters.base import DatabaseAdapter, quote_identifier, serialize_value
from wardendb.models import QueryResult

_SQLITE_SUFFIXES = {".db", ".sqlite", ".sqlite3"}


class SQLiteAdapter(DatabaseAdapter):
    """Adapter for local SQLite databases (single file or directory of files)."""

    def _target_path(self) -> Path:
        raw = self.config.database or self.config.host or ":memory:"
        return Path(raw).expanduser()

    def _is_directory_mode(self) -> bool:
        if self.config.database == ":memory:":
            return False
        path = self._target_path()
        return path.exists() and path.is_dir()

    def _directory_map(self) -> dict[str, Path]:
        root = self._target_path()
        if not root.is_dir():
            return {}
        files = sorted(
            p for p in root.iterdir() if p.is_file() and p.suffix.lower() in _SQLITE_SUFFIXES
        )
        return {p.stem: p for p in files}

    def _connect(self, database: str | None = None) -> sqlite3.Connection:
        if self._is_directory_mode():
            db_map = self._directory_map()
            target_name = database or next(iter(db_map), None)
            if not target_name or target_name not in db_map:
                raise FileNotFoundError(f"SQLite database '{database}' not found in directory.")
            conn = sqlite3.connect(str(db_map[target_name]))
        else:
            raw = self.config.database or ":memory:"
            if raw != ":memory:":
                Path(raw).expanduser().parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(raw if raw == ":memory:" else str(Path(raw).expanduser()))
        conn.row_factory = sqlite3.Row
        return conn

    def test_connection(self) -> tuple[bool, str]:
        try:
            if self._is_directory_mode():
                dbs = self.list_databases()
                return True, f"SQLite directory accessible ({len(dbs)} database(s))."
            with self._connect() as conn:
                conn.execute("SELECT 1").fetchone()
            return True, "SQLite connection succeeded."
        except Exception as exc:
            return False, f"SQLite connection failed: {exc}"

    def list_databases(self) -> list[str]:
        if self._is_directory_mode():
            return list(self._directory_map().keys())
        with self._connect() as conn:
            rows = conn.execute("PRAGMA database_list").fetchall()
            dbs = [str(row["name"]) for row in rows if row["name"]]
            return dbs or ["main"]

    def list_tables(self, database: str, schema: str | None = None) -> list[dict[str, Any]]:
        db_alias = "main" if self._is_directory_mode() else (database or "main")
        with self._connect(database) as conn:
            sql = (
                f"SELECT name, type FROM {quote_identifier(db_alias)}.sqlite_master "
                "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
            rows = conn.execute(sql).fetchall()
            return [{"schema": db_alias, "name": row["name"], "type": row["type"]} for row in rows]

    def describe_table(
        self, database: str, table: str, schema: str | None = None
    ) -> list[dict[str, Any]]:
        db_alias = "main" if self._is_directory_mode() else (database or "main")
        with self._connect(database) as conn:
            sql = f"PRAGMA {quote_identifier(db_alias)}.table_info({quote_identifier(table)})"
            rows = conn.execute(sql).fetchall()
            return [
                {
                    "column": row["name"],
                    "type": row["type"],
                    "nullable": not bool(row["notnull"]),
                    "default": serialize_value(row["dflt_value"]),
                    "primary_key": bool(row["pk"]),
                }
                for row in rows
            ]

    def execute_query(self, database: str, query: str, max_rows: int = 200) -> QueryResult:
        start = time.perf_counter()
        with self._connect(database) as conn:
            cursor = conn.cursor()
            # execute() handles single statements; executescript() handles multi-statements.
            stripped = query.strip()
            has_multi = ";" in stripped.rstrip(";")
            if not has_multi:
                cursor.execute(stripped)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    fetched = cursor.fetchmany(max_rows + 1)
                    truncated = len(fetched) > max_rows
                    rows = [[serialize_value(val) for val in row] for row in fetched[:max_rows]]
                    conn.commit()
                    elapsed = (time.perf_counter() - start) * 1000.0
                    return QueryResult(
                        columns=columns,
                        rows=rows,
                        row_count=len(rows),
                        truncated=truncated,
                        execution_ms=round(elapsed, 2),
                    )
                conn.commit()
                elapsed = (time.perf_counter() - start) * 1000.0
                affected = cursor.rowcount if cursor.rowcount >= 0 else None
                cnt = affected if affected is not None else 0
                return QueryResult(
                    affected_rows=affected,
                    execution_ms=round(elapsed, 2),
                    message=f"Statement executed ({cnt} rows affected).",
                )

            conn.executescript(stripped)
            conn.commit()
            elapsed = (time.perf_counter() - start) * 1000.0
            return QueryResult(
                execution_ms=round(elapsed, 2),
                message="Script executed successfully.",
            )
