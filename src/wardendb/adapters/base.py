"""Base database adapter interface and factory."""

from __future__ import annotations

import base64
from abc import ABC, abstractmethod
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from uuid import UUID

from wardendb.models import ConnectionConfig, ConnectionSecret, DatabaseType, QueryResult


class SessionExpiredError(RuntimeError):
    """Raised when an authenticated database/SSO session has expired and needs renewal."""

    def __init__(self, reason: str, original_error: Exception | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.original_error = original_error


def serialize_value(value: Any) -> Any:
    """Convert driver-native Python types into JSON-serializable values."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value) if value.as_tuple().exponent != 0 else int(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return base64.b64encode(raw).decode("ascii")
    if isinstance(value, list):
        return [serialize_value(v) for v in value]
    if isinstance(value, tuple):
        return [serialize_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): serialize_value(v) for k, v in value.items()}
    return str(value)


def quote_identifier(identifier: str, quote_char: str = '"') -> str:
    """Safely quote a SQL identifier."""
    escaped = identifier.replace(quote_char, quote_char * 2)
    return f"{quote_char}{escaped}{quote_char}"


class DatabaseAdapter(ABC):
    """Abstract adapter implemented by every database engine."""

    def __init__(self, config: ConnectionConfig, secret: ConnectionSecret) -> None:
        self.config = config
        self.secret = secret

    @abstractmethod
    def test_connection(self) -> tuple[bool, str]:
        """Verify connectivity and credentials."""

    @abstractmethod
    def list_databases(self) -> list[str]:
        """List databases accessible with the owner's credentials."""

    @abstractmethod
    def list_tables(self, database: str, schema: str | None = None) -> list[dict[str, Any]]:
        """List tables or collections in the target database."""

    @abstractmethod
    def describe_table(
        self, database: str, table: str, schema: str | None = None
    ) -> list[dict[str, Any]]:
        """Return column/field definitions for a table or collection."""

    @abstractmethod
    def execute_query(self, database: str, query: str, max_rows: int = 200) -> QueryResult:
        """Execute a SQL query/statement against the target database."""

    def execute_mongodb_operation(
        self,
        database: str,
        collection: str | None,
        operation: str,
        payload: dict[str, Any] | None = None,
        max_rows: int = 200,
    ) -> QueryResult:
        """Execute a MongoDB operation (implemented only by MongoDBAdapter)."""
        raise NotImplementedError(
            f"MongoDB operations are not supported on {self.config.db_type.display_name}."
        )

    def has_open_session(self) -> bool:
        """Whether this adapter currently holds a live persistent session."""
        return False

    def ping_open_session(self) -> tuple[bool, str]:
        """Check an already-open session without triggering interactive SSO login."""
        return True, "stateless"

    def renew_session(self) -> tuple[bool, str]:
        """Re-authenticate and refresh the database session."""
        return self.test_connection()

    def close_session(self) -> None:
        """Close and evict any cached persistent session."""
        return None

    def is_session_expired_exception(self, exc: Exception) -> bool:
        """Return True if exc indicates an expired authentication/SSO session."""
        msg = str(exc).lower()
        return any(
            needle in msg
            for needle in (
                "token has expired",
                "session has expired",
                "session no longer exists",
                "authentication token",
            )
        )


def create_adapter(config: ConnectionConfig, secret: ConnectionSecret) -> DatabaseAdapter:
    """Instantiate the concrete DatabaseAdapter for config.db_type."""
    if config.db_type == DatabaseType.SQLITE:
        from wardendb.adapters.sqlite_adapter import SQLiteAdapter

        return SQLiteAdapter(config, secret)
    if config.db_type == DatabaseType.POSTGRESQL:
        from wardendb.adapters.postgres_adapter import PostgresAdapter

        return PostgresAdapter(config, secret)
    if config.db_type == DatabaseType.MYSQL:
        from wardendb.adapters.mysql_adapter import MySQLAdapter

        return MySQLAdapter(config, secret)
    if config.db_type == DatabaseType.SNOWFLAKE:
        from wardendb.adapters.snowflake_adapter import SnowflakeAdapter

        return SnowflakeAdapter(config, secret)
    if config.db_type == DatabaseType.MSSQL:
        from wardendb.adapters.mssql_adapter import MSSQLAdapter

        return MSSQLAdapter(config, secret)
    if config.db_type == DatabaseType.MONGODB:
        from wardendb.adapters.mongodb_adapter import MongoDBAdapter

        return MongoDBAdapter(config, secret)

    raise ValueError(f"Unsupported database type: {config.db_type}")
