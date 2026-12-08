"""Snowflake database adapter with persistent Okta SSO session pooling."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable, TypeVar

from wardendb.adapters.base import (
    DatabaseAdapter,
    SessionExpiredError,
    quote_identifier,
    serialize_value,
)
from wardendb.models import QueryResult

_T = TypeVar("_T")

_SNOWFLAKE_EXPIRED_ERRNOS = {
    390114,  # Authentication token has expired
    390111,  # Session no longer exists
    390112,  # Master token expired
    390113,  # Session token invalid
    390100,  # Session gone / invalid
    390144,  # Token refresh failed
    250001,  # Connection closed / re-authentication needed
}

_SNOWFLAKE_EXPIRED_PATTERNS = (
    "authentication token has expired",
    "session no longer exists",
    "token has expired",
    "master token",
    "id token",
    "re-authenticate",
    "browser authentication",
    "externalbrowser",
    "okta",
    "401 unauthorized",
    "the user must authenticate again",
)


class _SnowflakeSessionPool:
    """Thread-safe pool of persistent Snowflake connections keyed by connection_id."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._entries: dict[str, tuple[Any | None, threading.RLock]] = {}

    def get_lock(self, connection_id: str) -> threading.RLock:
        with self._guard:
            entry = self._entries.get(connection_id)
            if entry is None:
                lock = threading.RLock()
                self._entries[connection_id] = (None, lock)
                return lock
            return entry[1]

    def get_conn(self, connection_id: str) -> Any | None:
        with self._guard:
            entry = self._entries.get(connection_id)
            return entry[0] if entry else None

    def set_conn(self, connection_id: str, conn: Any | None) -> None:
        with self._guard:
            entry = self._entries.get(connection_id)
            lock = entry[1] if entry else threading.RLock()
            self._entries[connection_id] = (conn, lock)

    def evict(self, connection_id: str) -> Any | None:
        with self._guard:
            entry = self._entries.get(connection_id)
            if entry is None:
                return None
            conn, lock = entry
            self._entries[connection_id] = (None, lock)
            return conn

    def clear(self) -> None:
        with self._guard:
            conns = [conn for conn, _ in self._entries.values() if conn is not None]
            self._entries.clear()
        for conn in conns:
            try:
                conn.close()
            except Exception:
                pass


_SNOWFLAKE_POOL = _SnowflakeSessionPool()


def clear_snowflake_pool() -> None:
    """Close and evict all cached Snowflake connections (used on shutdown and in tests)."""
    _SNOWFLAKE_POOL.clear()


def _conn_is_closed(conn: Any) -> bool:
    fn = getattr(conn, "is_closed", None)
    if callable(fn):
        try:
            # Explicit `is True` avoids treating MagicMock() as closed in unit tests.
            return fn() is True
        except Exception:
            return True
    return False


class SnowflakeAdapter(DatabaseAdapter):
    """Adapter for Snowflake via snowflake-connector-python."""

    def _open_raw_connection(self, database: str | None = None):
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

        if self.config.extra_params:
            kwargs.update(self.config.extra_params)

        if self.config.keep_alive:
            kwargs.setdefault("client_session_keep_alive", True)
            kwargs.setdefault("client_store_temporary_credential", True)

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

    def is_session_expired_exception(self, exc: Exception) -> bool:
        """Detect Snowflake / Okta SSO session or token expiration errors."""
        errno = getattr(exc, "errno", None)
        if isinstance(errno, int) and errno in _SNOWFLAKE_EXPIRED_ERRNOS:
            return True
        msg = str(exc).lower()
        return any(pattern in msg for pattern in _SNOWFLAKE_EXPIRED_PATTERNS)

    def has_open_session(self) -> bool:
        """Return True if a cached live Snowflake connection exists."""
        conn = _SNOWFLAKE_POOL.get_conn(self.config.id)
        return conn is not None and not _conn_is_closed(conn)

    def close_session(self) -> None:
        """Close and evict any cached Snowflake connection for this config."""
        lock = _SNOWFLAKE_POOL.get_lock(self.config.id)
        with lock:
            conn = _SNOWFLAKE_POOL.evict(self.config.id)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _run_with_session(self, database: str | None, fn: Callable[[Any], _T]) -> _T:
        if not self.config.keep_alive:
            try:
                with self._open_raw_connection(database) as conn:
                    return fn(conn)
            except SessionExpiredError:
                raise
            except Exception as exc:
                if self.is_session_expired_exception(exc):
                    raise SessionExpiredError(str(exc), original_error=exc) from exc
                raise

        lock = _SNOWFLAKE_POOL.get_lock(self.config.id)
        with lock:
            conn = _SNOWFLAKE_POOL.get_conn(self.config.id)
            if conn is None or _conn_is_closed(conn):
                try:
                    conn = self._open_raw_connection(database)
                except Exception as exc:
                    if self.is_session_expired_exception(exc):
                        raise SessionExpiredError(str(exc), original_error=exc) from exc
                    raise
                _SNOWFLAKE_POOL.set_conn(self.config.id, conn)

            try:
                return fn(conn)
            except Exception as exc:
                if self.is_session_expired_exception(exc):
                    self.close_session()
                    raise SessionExpiredError(str(exc), original_error=exc) from exc
                if _conn_is_closed(conn):
                    self.close_session()
                raise

    def ping_open_session(self) -> tuple[bool, str]:
        """Validate an existing pooled session with SELECT 1 without opening a browser."""
        lock = _SNOWFLAKE_POOL.get_lock(self.config.id)
        with lock:
            conn = _SNOWFLAKE_POOL.get_conn(self.config.id)
            if conn is None or _conn_is_closed(conn):
                return True, "No open session."
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
                return True, "Session active."
            except Exception as exc:
                if self.is_session_expired_exception(exc):
                    self.close_session()
                    return False, str(exc)
                return False, str(exc)

    def renew_session(self) -> tuple[bool, str]:
        """Force a fresh Snowflake / Okta SSO authentication and cache the new session."""
        self.close_session()
        return self.test_connection()

    def test_connection(self) -> tuple[bool, str]:
        try:
            def _check(conn: Any) -> str:
                with conn.cursor() as cur:
                    cur.execute("SELECT CURRENT_VERSION()")
                    row = cur.fetchone()
                return str(row[0]) if row else "ok"

            version = self._run_with_session(None, _check)
            return True, f"Snowflake connected: version {version}"
        except Exception as exc:
            return False, f"Snowflake connection failed: {exc}"

    def list_databases(self) -> list[str]:
        def _run(conn: Any) -> list[str]:
            with conn.cursor() as cur:
                cur.execute("SHOW DATABASES")
                cols = [d[0].lower() for d in cur.description] if cur.description else []
                name_idx = cols.index("name") if "name" in cols else 1
                return [str(r[name_idx]) for r in cur.fetchall()]

        return self._run_with_session(None, _run)

    def list_tables(self, database: str, schema: str | None = None) -> list[dict[str, Any]]:
        def _run(conn: Any) -> list[dict[str, Any]]:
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

        return self._run_with_session(database, _run)

    def describe_table(
        self, database: str, table: str, schema: str | None = None
    ) -> list[dict[str, Any]]:
        target = (
            f"{quote_identifier(database)}.{quote_identifier(schema)}.{quote_identifier(table)}"
            if schema
            else f"{quote_identifier(database)}.{quote_identifier(table)}"
        )

        def _run(conn: Any) -> list[dict[str, Any]]:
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

        return self._run_with_session(database, _run)

    def execute_query(self, database: str, query: str, max_rows: int = 200) -> QueryResult:
        start = time.perf_counter()

        def _run(conn: Any) -> QueryResult:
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

        return self._run_with_session(database, _run)
