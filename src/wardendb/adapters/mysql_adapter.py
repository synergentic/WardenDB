"""MySQL database adapter."""

from __future__ import annotations

import time
from typing import Any

from wardendb.adapters.base import DatabaseAdapter, quote_identifier, serialize_value
from wardendb.models import QueryResult


class MySQLAdapter(DatabaseAdapter):
    """Adapter for MySQL via pymysql."""

    def _connect(self, database: str | None = None):
        import pymysql

        kwargs: dict[str, Any] = {
            "host": self.config.host or "localhost",
            "port": self.config.port or 3306,
            "user": self.config.username or "root",
            "password": self.secret.password or "",
            "connect_timeout": 10,
            "autocommit": False,
        }
        target_db = database or self.config.database
        if target_db:
            kwargs["database"] = target_db
        return pymysql.connect(**kwargs)

    def test_connection(self) -> tuple[bool, str]:
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT VERSION()")
                    row = cur.fetchone()
            return True, f"MySQL connected: {row[0] if row else 'ok'}"
        except Exception as exc:
            return False, f"MySQL connection failed: {exc}"

    def list_databases(self) -> list[str]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SHOW DATABASES")
                return [str(r[0]) for r in cur.fetchall()]

    def list_tables(self, database: str, schema: str | None = None) -> list[dict[str, Any]]:
        target_db = schema or database
        with self._connect(target_db) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT table_schema, table_name, table_type "
                    "FROM information_schema.tables "
                    "WHERE table_schema = %s ORDER BY table_name",
                    (target_db,),
                )
                return [{"schema": r[0], "name": r[1], "type": r[2]} for r in cur.fetchall()]

    def describe_table(
        self, database: str, table: str, schema: str | None = None
    ) -> list[dict[str, Any]]:
        target_db = schema or database
        with self._connect(target_db) as conn:
            with conn.cursor() as cur:
                cur.execute(f"DESCRIBE {quote_identifier(table, '`')}")
                return [
                    {
                        "column": r[0],
                        "type": r[1],
                        "nullable": r[2] == "YES",
                        "key": r[3],
                        "default": serialize_value(r[4]),
                    }
                    for r in cur.fetchall()
                ]

    def execute_query(self, database: str, query: str, max_rows: int = 200) -> QueryResult:
        start = time.perf_counter()
        with self._connect(database) as conn:
            with conn.cursor() as cur:
                cur.execute(query)
                if cur.description:
                    columns = [d[0] for d in cur.description]
                    fetched = cur.fetchmany(max_rows + 1)
                    truncated = len(fetched) > max_rows
                    rows = [[serialize_value(v) for v in row] for row in fetched[:max_rows]]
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
                affected = cur.rowcount if cur.rowcount >= 0 else None
                cnt = affected if affected is not None else 0
                return QueryResult(
                    affected_rows=affected,
                    execution_ms=round(elapsed, 2),
                    message=f"Statement executed ({cnt} rows affected).",
                )
