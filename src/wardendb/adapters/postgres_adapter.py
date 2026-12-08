"""PostgreSQL database adapter."""

from __future__ import annotations

import time
from typing import Any

from wardendb.adapters.base import DatabaseAdapter, serialize_value
from wardendb.models import QueryResult


class PostgresAdapter(DatabaseAdapter):
    """Adapter for PostgreSQL via psycopg."""

    def _connect(self, database: str | None = None):
        import psycopg

        target_db = database or self.config.database or "postgres"
        return psycopg.connect(
            host=self.config.host or "localhost",
            port=self.config.port or 5432,
            user=self.config.username,
            password=self.secret.password,
            dbname=target_db,
            connect_timeout=10,
        )

    def test_connection(self) -> tuple[bool, str]:
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT version()")
                    row = cur.fetchone()
            return True, f"PostgreSQL connected: {row[0] if row else 'ok'}"
        except Exception as exc:
            return False, f"PostgreSQL connection failed: {exc}"

    def list_databases(self) -> list[str]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT datname FROM pg_database "
                    "WHERE datistemplate = false "
                    "AND has_database_privilege(current_user, datname, 'CONNECT') "
                    "ORDER BY datname"
                )
                return [str(r[0]) for r in cur.fetchall()]

    def list_tables(self, database: str, schema: str | None = None) -> list[dict[str, Any]]:
        with self._connect(database) as conn:
            with conn.cursor() as cur:
                if schema:
                    cur.execute(
                        "SELECT table_schema, table_name, table_type "
                        "FROM information_schema.tables "
                        "WHERE table_schema = %s ORDER BY table_schema, table_name",
                        (schema,),
                    )
                else:
                    cur.execute(
                        "SELECT table_schema, table_name, table_type "
                        "FROM information_schema.tables "
                        "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') "
                        "ORDER BY table_schema, table_name"
                    )
                return [{"schema": r[0], "name": r[1], "type": r[2]} for r in cur.fetchall()]

    def describe_table(
        self, database: str, table: str, schema: str | None = None
    ) -> list[dict[str, Any]]:
        target_schema = schema or "public"
        with self._connect(database) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT column_name, data_type, is_nullable, column_default "
                    "FROM information_schema.columns "
                    "WHERE table_schema = %s AND table_name = %s "
                    "ORDER BY ordinal_position",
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
                    columns = [d.name for d in cur.description]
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
