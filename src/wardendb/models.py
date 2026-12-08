"""Domain models for WardenDB connections, permissions, approvals, and activity."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class DatabaseType(str, Enum):
    """Supported database engine types."""

    SQLITE = "sqlite"
    POSTGRESQL = "postgresql"
    MYSQL = "mysql"
    SNOWFLAKE = "snowflake"
    MSSQL = "mssql"
    MONGODB = "mongodb"

    @property
    def display_name(self) -> str:
        """Human-friendly engine name."""
        return _DB_DISPLAY_NAMES[self]

    @property
    def default_port(self) -> int | None:
        """Default TCP port for network engines."""
        return _DB_DEFAULT_PORTS[self]


_DB_DISPLAY_NAMES: dict[DatabaseType, str] = {
    DatabaseType.SQLITE: "SQLite",
    DatabaseType.POSTGRESQL: "PostgreSQL",
    DatabaseType.MYSQL: "MySQL",
    DatabaseType.SNOWFLAKE: "Snowflake",
    DatabaseType.MSSQL: "SQL Server",
    DatabaseType.MONGODB: "MongoDB",
}

_DB_DEFAULT_PORTS: dict[DatabaseType, int | None] = {
    DatabaseType.SQLITE: None,
    DatabaseType.POSTGRESQL: 5432,
    DatabaseType.MYSQL: 3306,
    DatabaseType.SNOWFLAKE: 443,
    DatabaseType.MSSQL: 1433,
    DatabaseType.MONGODB: 27017,
}


class AccessLevel(str, Enum):
    """Owner decision level for an agent's connection request."""

    ALL = "all"
    LIMITED = "limited"
    DENIED = "denied"


class Permission(str, Enum):
    """Granular database operation permissions."""

    # SQL DML
    SELECT = "SELECT"
    INSERT = "INSERT"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    MERGE = "MERGE"
    TRUNCATE = "TRUNCATE"

    # SQL DDL
    CREATE_TABLE = "CREATE_TABLE"
    ALTER_TABLE = "ALTER_TABLE"
    DROP_TABLE = "DROP_TABLE"
    CREATE_VIEW = "CREATE_VIEW"
    DROP_VIEW = "DROP_VIEW"
    CREATE_INDEX = "CREATE_INDEX"
    DROP_INDEX = "DROP_INDEX"
    CREATE_SCHEMA = "CREATE_SCHEMA"
    DROP_SCHEMA = "DROP_SCHEMA"
    CREATE_DATABASE = "CREATE_DATABASE"
    DROP_DATABASE = "DROP_DATABASE"

    # SQL Metadata / Admin / Vendor-specific
    SHOW_METADATA = "SHOW_METADATA"
    DESCRIBE_METADATA = "DESCRIBE_METADATA"
    EXPLAIN = "EXPLAIN"
    USE_CONTEXT = "USE_CONTEXT"
    PRAGMA_READ = "PRAGMA_READ"
    PRAGMA_WRITE = "PRAGMA_WRITE"
    ATTACH_DATABASE = "ATTACH_DATABASE"
    VACUUM = "VACUUM"
    CALL_PROCEDURE = "CALL_PROCEDURE"
    EXEC_PROCEDURE = "EXEC_PROCEDURE"
    COPY = "COPY"
    CREATE_STAGE = "CREATE_STAGE"
    GRANT_REVOKE = "GRANT_REVOKE"

    # MongoDB
    FIND = "FIND"
    AGGREGATE = "AGGREGATE"
    COUNT = "COUNT"
    DISTINCT = "DISTINCT"
    LIST_COLLECTIONS = "LIST_COLLECTIONS"
    MONGO_INSERT = "MONGO_INSERT"
    MONGO_UPDATE = "MONGO_UPDATE"
    MONGO_DELETE = "MONGO_DELETE"
    CREATE_COLLECTION = "CREATE_COLLECTION"
    DROP_COLLECTION = "DROP_COLLECTION"
    MONGO_CREATE_INDEX = "MONGO_CREATE_INDEX"
    MONGO_DROP_INDEX = "MONGO_DROP_INDEX"
    RUN_COMMAND = "RUN_COMMAND"


PermissionCategory = Literal["Read", "Write", "Schema / DDL", "Admin"]


class PermissionMetadata(BaseModel):
    """Descriptive metadata for rendering a permission in the UI."""

    code: Permission
    label: str
    category: PermissionCategory
    description: str


class ConnectionConfig(BaseModel):
    """Non-secret configuration for a user-owned database connection."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    name: str
    db_type: DatabaseType
    host: str | None = None
    port: int | None = None
    username: str | None = None
    account: str | None = None
    warehouse: str | None = None
    role: str | None = None
    authenticator: str | None = None
    database: str | None = None
    uri: str | None = None
    extra_params: dict[str, Any] = Field(default_factory=dict)
    keep_alive: bool = True
    auto_renew_prompt: bool = True
    has_secret: bool = False
    secret_ref: str | None = None


ConnectionStatus = Literal["unknown", "connected", "expired", "renewing", "error"]


class ConnectionHealth(BaseModel):
    """Live session health and expiration status for a configured connection."""

    connection_id: str
    connection_name: str
    db_type: DatabaseType
    status: ConnectionStatus = "unknown"
    last_checked_at: datetime | None = None
    last_connected_at: datetime | None = None
    expired_since: datetime | None = None
    last_error: str | None = None
    waiting_agents: list[str] = Field(default_factory=list)


class ConnectionSecret(BaseModel):
    """Secret material stored in OS keyring or encrypted local vault."""

    password: str | None = None
    private_key_path: str | None = None
    private_key_passphrase: str | None = None
    uri: str | None = None


class AccessRequest(BaseModel):
    """Pending request from an agent awaiting owner approval."""

    request_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    agent_name: str
    connection_id: str
    connection_name: str
    db_type: DatabaseType
    reason: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    available_databases: list[str] = Field(default_factory=list)


class ApprovalDecision(BaseModel):
    """Owner's response to an agent's access request."""

    access_level: AccessLevel
    allowed_databases: list[str] = Field(default_factory=list)
    allowed_permissions: list[Permission] = Field(default_factory=list)


class AccessGrant(BaseModel):
    """Active permission grant bound to an (agent, connection) pair."""

    grant_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    agent_name: str
    connection_id: str
    connection_name: str
    db_type: DatabaseType
    access_level: AccessLevel
    allowed_databases: list[str] = Field(default_factory=list)
    allowed_permissions: list[Permission] = Field(default_factory=list)
    granted_at: datetime = Field(default_factory=utc_now)
    revoked: bool = False


class QueryResult(BaseModel):
    """Normalized result returned by any database adapter."""

    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    documents: list[dict[str, Any]] | None = None
    row_count: int = 0
    affected_rows: int | None = None
    truncated: bool = False
    execution_ms: float = 0.0
    message: str | None = None


ActivityAction = Literal[
    "access_request",
    "access_granted",
    "access_denied",
    "access_revoked",
    "query",
    "mongodb_op",
    "metadata",
    "blocked",
    "session_expired",
    "session_renewed",
]

ActivityStatus = Literal["ok", "error", "blocked", "pending"]


class ActivityEvent(BaseModel):
    """Real-time observability record of an agent action and database response."""

    event_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    timestamp: datetime = Field(default_factory=utc_now)
    agent_name: str
    connection_name: str
    db_type: DatabaseType
    database: str | None = None
    action: ActivityAction
    request_payload: str
    response_payload: str
    status: ActivityStatus
    duration_ms: float | None = None
