"""Microsoft SQL Server database adapter."""

from __future__ import annotations

import time
from typing import Any

from wardendb.adapters.base import DatabaseAdapter, serialize_value
from wardendb.models import QueryResult


class MSSQLAdapter(DatabaseAdapter):
    """Adapter for SQL Server via pymssql."""

    def _connect(self, database: str | None = None):
        import pymssql

        return pymssql.connect(
            server=self.config.host or "localhost",
            port=self.config.port or 1433,
            user=self.config.username or "",
            password=self.secret.password or "",
            database=database or self.config.database or "master",
            login_timeout=10,
        )

    def test_connection(self) -> tuple[bool, str]:
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT @@VERSION")
                    row = cur.fetchone()
            return True, f"SQL Server connected: {str(row[0]).splitlines()[0] if row else 'ok'}"
        except Exception as exc:
            return False, f"SQL Server connection failed: {exc}"

    def list_databases(self) -> list[str]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT name FROM sys.databases WHERE HAS_DBACCESS(name) = 1 ORDER BY name"
                )
                return [str(r[0]) for r in cur.fetchall()]

    def list_tables(self, database: str, schema: str | None = None) -> list[dict[str, Any]]:
        with self._connect(database) as conn:
            with conn.cursor() as cur:
                if schema:
                    cur.execute(
                        "SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE "
                        "FROM INFORMATION_SCHEMA.TABLES "
                        "WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME",
                        (schema,),
                    )
                else:
                    cur.execute(
                        "SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE "
                        "FROM INFORMATION_SCHEMA.TABLES "
                        "ORDER BY TABLE_SCHEMA, TABLE_NAME"
                    )
                return [{"schema": r[0], "name": r[1], "type": r[2]} for r in cur.fetchall()]

    def describe_table(
        self, database: str, table: str, schema: str | None = None
    ) -> list[dict[str, Any]]:
        target_schema = schema or "dbo"
        with self._connect(database) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE, COLUMN_DEFAULT "
                    "FROM INFORMATION_SCHEMA.COLUMNS "
                    "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s "
                    "ORDER BY ORDINAL_POSITION",
                    (target_schema, table),
                )
                return [
                    {
                        "column": r[0],
                        "type": r[1],
                        "nullable": r[2] == "YES",
                        "default": serialize_value(r[3]),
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
