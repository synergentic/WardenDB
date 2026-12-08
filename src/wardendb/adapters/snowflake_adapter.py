"""Snowflake database adapter."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from wardendb.adapters.base import DatabaseAdapter, quote_identifier, serialize_value
from wardendb.models import QueryResult


class SnowflakeAdapter(DatabaseAdapter):
    """Adapter for Snowflake via snowflake-connector-python."""

    def _connect(self, database: str | None = None):
        import snowflake.connector

        kwargs: dict[str, Any] = {
            "account": self.config.account or "",
            "user": self.config.username or "",
        }
        if self.secret.password:
            kwargs["password"] = self.secret.password
        if self.config.warehouse:
            kwargs["warehouse"] = self.config.warehouse
        if self.config.role:
            kwargs["role"] = self.config.role
        if self.config.authenticator:
            kwargs["authenticator"] = self.config.authenticator
        target_db = database or self.config.database
        if target_db:
            kwargs["database"] = target_db

        if self.secret.private_key_path:
            kwargs["private_key"] = self._load_private_key_der(
                self.secret.private_key_path,
                self.secret.private_key_passphrase,
            )

        return snowflake.connector.connect(**kwargs)

    @staticmethod
    def _load_private_key_der(key_path: str, passphrase: str | None) -> bytes:
        from cryptography.hazmat.primitives import serialization

        raw = Path(key_path).expanduser().read_bytes()
        pwd = passphrase.encode("utf-8") if passphrase else None
        p_key = serialization.load_pem_private_key(raw, password=pwd)
        return p_key.private_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )

    def test_connection(self) -> tuple[bool, str]:
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT CURRENT_VERSION()")
                    row = cur.fetchone()
            return True, f"Snowflake connected: version {row[0] if row else 'ok'}"
        except Exception as exc:
            return False, f"Snowflake connection failed: {exc}"

    def list_databases(self) -> list[str]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SHOW DATABASES")
                # SHOW DATABASES returns column 'name' at index 1
                cols = [d[0].lower() for d in cur.description] if cur.description else []
                name_idx = cols.index("name") if "name" in cols else 1
                return [str(r[name_idx]) for r in cur.fetchall()]

    def list_tables(self, database: str, schema: str | None = None) -> list[dict[str, Any]]:
        with self._connect(database) as conn:
            with conn.cursor() as cur:
                if schema:
                    cur.execute(
                        f"SHOW TABLES IN {quote_identifier(database)}.{quote_identifier(schema)}"
                    )
                else:
                    cur.execute(f"SHOW TABLES IN DATABASE {quote_identifier(database)}")
                cols = [d[0].lower() for d in cur.description] if cur.description else []
                name_idx = cols.index("name") if "name" in cols else 1
                schema_idx = cols.index("schema_name") if "schema_name" in cols else 3
                kind_idx = cols.index("kind") if "kind" in cols else 4
                return [
                    {
                        "schema": r[schema_idx] if len(r) > schema_idx else (schema or "PUBLIC"),
                        "name": r[name_idx],
                        "type": r[kind_idx] if len(r) > kind_idx else "TABLE",
                    }
                    for r in cur.fetchall()
                ]

    def describe_table(
        self, database: str, table: str, schema: str | None = None
    ) -> list[dict[str, Any]]:
        target = (
            f"{quote_identifier(database)}.{quote_identifier(schema)}.{quote_identifier(table)}"
            if schema
            else f"{quote_identifier(database)}.{quote_identifier(table)}"
        )
        with self._connect(database) as conn:
            with conn.cursor() as cur:
                cur.execute(f"DESCRIBE TABLE {target}")
                return [
                    {
                        "column": r[0],
                        "type": r[1],
                        "nullable": r[3] == "Y" if len(r) > 3 else True,
                        "default": serialize_value(r[4]) if len(r) > 4 else None,
                    }
                    for r in cur.fetchall()
                ]

    def execute_query(self, database: str, query: str, max_rows: int = 200) -> QueryResult:
        start = time.perf_counter()
        with self._connect(database) as conn:
            with conn.cursor() as cur:
                cur.execute(f"USE DATABASE {quote_identifier(database)}")
                cur.execute(query)
                if cur.description:
                    columns = [d[0] for d in cur.description]
                    fetched = cur.fetchmany(max_rows + 1)
                    truncated = len(fetched) > max_rows
                    rows = [[serialize_value(v) for v in row] for row in fetched[:max_rows]]
                    elapsed = (time.perf_counter() - start) * 1000.0
                    return QueryResult(
                        columns=columns,
                        rows=rows,
                        row_count=len(rows),
                        truncated=truncated,
                        execution_ms=round(elapsed, 2),
                    )
                elapsed = (time.perf_counter() - start) * 1000.0
                affected = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else None
                cnt = affected if affected is not None else 0
                return QueryResult(
                    affected_rows=affected,
                    execution_ms=round(elapsed, 2),
                    message=f"Statement executed ({cnt} rows affected).",
                )
