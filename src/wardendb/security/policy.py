"""Database-type-specific permission catalogs and SQL/NoSQL policy enforcement."""

from __future__ import annotations

import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from wardendb.models import AccessGrant, AccessLevel, DatabaseType, Permission, PermissionMetadata

_PERMISSION_META: dict[Permission, PermissionMetadata] = {
    Permission.SELECT: PermissionMetadata(
        code=Permission.SELECT,
        label="Select",
        category="Read",
        description="Read rows with SELECT / WITH queries",
    ),
    Permission.INSERT: PermissionMetadata(
        code=Permission.INSERT,
        label="Insert",
        category="Write",
        description="Insert new rows into tables",
    ),
    Permission.UPDATE: PermissionMetadata(
        code=Permission.UPDATE,
        label="Update",
        category="Write",
        description="Modify existing rows in tables",
    ),
    Permission.DELETE: PermissionMetadata(
        code=Permission.DELETE,
        label="Delete",
        category="Write",
        description="Delete rows from tables",
    ),
    Permission.MERGE: PermissionMetadata(
        code=Permission.MERGE,
        label="Merge",
        category="Write",
        description="Execute MERGE / upsert statements",
    ),
    Permission.TRUNCATE: PermissionMetadata(
        code=Permission.TRUNCATE,
        label="Truncate",
        category="Write",
        description="Remove all rows with TRUNCATE TABLE",
    ),
    Permission.CREATE_TABLE: PermissionMetadata(
        code=Permission.CREATE_TABLE,
        label="Create Table",
        category="Schema / DDL",
        description="Create new tables",
    ),
    Permission.ALTER_TABLE: PermissionMetadata(
        code=Permission.ALTER_TABLE,
        label="Alter Table",
        category="Schema / DDL",
        description="Modify table columns or constraints",
    ),
    Permission.DROP_TABLE: PermissionMetadata(
        code=Permission.DROP_TABLE,
        label="Drop Table",
        category="Schema / DDL",
        description="Drop tables",
    ),
    Permission.CREATE_VIEW: PermissionMetadata(
        code=Permission.CREATE_VIEW,
        label="Create View",
        category="Schema / DDL",
        description="Create views",
    ),
    Permission.DROP_VIEW: PermissionMetadata(
        code=Permission.DROP_VIEW,
        label="Drop View",
        category="Schema / DDL",
        description="Drop views",
    ),
    Permission.CREATE_INDEX: PermissionMetadata(
        code=Permission.CREATE_INDEX,
        label="Create Index",
        category="Schema / DDL",
        description="Create indexes",
    ),
    Permission.DROP_INDEX: PermissionMetadata(
        code=Permission.DROP_INDEX,
        label="Drop Index",
        category="Schema / DDL",
        description="Drop indexes",
    ),
    Permission.CREATE_SCHEMA: PermissionMetadata(
        code=Permission.CREATE_SCHEMA,
        label="Create Schema",
        category="Schema / DDL",
        description="Create schemas",
    ),
    Permission.DROP_SCHEMA: PermissionMetadata(
        code=Permission.DROP_SCHEMA,
        label="Drop Schema",
        category="Schema / DDL",
        description="Drop schemas",
    ),
    Permission.CREATE_DATABASE: PermissionMetadata(
        code=Permission.CREATE_DATABASE,
        label="Create Database",
        category="Schema / DDL",
        description="Create databases",
    ),
    Permission.DROP_DATABASE: PermissionMetadata(
        code=Permission.DROP_DATABASE,
        label="Drop Database",
        category="Schema / DDL",
        description="Drop databases",
    ),
    Permission.SHOW_METADATA: PermissionMetadata(
        code=Permission.SHOW_METADATA,
        label="Show Metadata",
        category="Read",
        description="Inspect objects with SHOW statements",
    ),
    Permission.DESCRIBE_METADATA: PermissionMetadata(
        code=Permission.DESCRIBE_METADATA,
        label="Describe Metadata",
        category="Read",
        description="Inspect columns and plans with DESCRIBE",
    ),
    Permission.EXPLAIN: PermissionMetadata(
        code=Permission.EXPLAIN,
        label="Explain",
        category="Read",
        description="View query execution plans with EXPLAIN",
    ),
    Permission.USE_CONTEXT: PermissionMetadata(
        code=Permission.USE_CONTEXT,
        label="Use Context",
        category="Admin",
        description="Switch active schema/warehouse/role with USE",
    ),
    Permission.PRAGMA_READ: PermissionMetadata(
        code=Permission.PRAGMA_READ,
        label="Pragma Read",
        category="Read",
        description="Read SQLite PRAGMA metadata",
    ),
    Permission.PRAGMA_WRITE: PermissionMetadata(
        code=Permission.PRAGMA_WRITE,
        label="Pragma Write",
        category="Admin",
        description="Modify SQLite PRAGMA settings",
    ),
    Permission.ATTACH_DATABASE: PermissionMetadata(
        code=Permission.ATTACH_DATABASE,
        label="Attach Database",
        category="Admin",
        description="Attach external SQLite database files",
    ),
    Permission.VACUUM: PermissionMetadata(
        code=Permission.VACUUM,
        label="Vacuum",
        category="Admin",
        description="Run VACUUM maintenance",
    ),
    Permission.CALL_PROCEDURE: PermissionMetadata(
        code=Permission.CALL_PROCEDURE,
        label="Call Procedure",
        category="Admin",
        description="Invoke stored procedures with CALL",
    ),
    Permission.EXEC_PROCEDURE: PermissionMetadata(
        code=Permission.EXEC_PROCEDURE,
        label="Exec Procedure",
        category="Admin",
        description="Execute stored procedures with EXEC/EXECUTE",
    ),
    Permission.COPY: PermissionMetadata(
        code=Permission.COPY,
        label="Copy Into/From",
        category="Write",
        description="Bulk load/unload data with COPY",
    ),
    Permission.CREATE_STAGE: PermissionMetadata(
        code=Permission.CREATE_STAGE,
        label="Create Stage",
        category="Schema / DDL",
        description="Create Snowflake stages",
    ),
    Permission.GRANT_REVOKE: PermissionMetadata(
        code=Permission.GRANT_REVOKE,
        label="Grant / Revoke",
        category="Admin",
        description="Manage database privileges (GRANT / REVOKE)",
    ),
    # MongoDB permissions
    Permission.FIND: PermissionMetadata(
        code=Permission.FIND,
        label="Find",
        category="Read",
        description="Query documents with find()",
    ),
    Permission.AGGREGATE: PermissionMetadata(
        code=Permission.AGGREGATE,
        label="Aggregate",
        category="Read",
        description="Run aggregation pipelines",
    ),
    Permission.COUNT: PermissionMetadata(
        code=Permission.COUNT,
        label="Count",
        category="Read",
        description="Count matching documents",
    ),
    Permission.DISTINCT: PermissionMetadata(
        code=Permission.DISTINCT,
        label="Distinct",
        category="Read",
        description="Read distinct field values",
    ),
    Permission.LIST_COLLECTIONS: PermissionMetadata(
        code=Permission.LIST_COLLECTIONS,
        label="List Collections",
        category="Read",
        description="List collections in a database",
    ),
    Permission.MONGO_INSERT: PermissionMetadata(
        code=Permission.MONGO_INSERT,
        label="Insert Documents",
        category="Write",
        description="Insert one or many documents",
    ),
    Permission.MONGO_UPDATE: PermissionMetadata(
        code=Permission.MONGO_UPDATE,
        label="Update Documents",
        category="Write",
        description="Update or replace documents",
    ),
    Permission.MONGO_DELETE: PermissionMetadata(
        code=Permission.MONGO_DELETE,
        label="Delete Documents",
        category="Write",
        description="Delete one or many documents",
    ),
    Permission.CREATE_COLLECTION: PermissionMetadata(
        code=Permission.CREATE_COLLECTION,
        label="Create Collection",
        category="Schema / DDL",
        description="Create new collections",
    ),
    Permission.DROP_COLLECTION: PermissionMetadata(
        code=Permission.DROP_COLLECTION,
        label="Drop Collection",
        category="Schema / DDL",
        description="Drop collections",
    ),
    Permission.MONGO_CREATE_INDEX: PermissionMetadata(
        code=Permission.MONGO_CREATE_INDEX,
        label="Create Index",
        category="Schema / DDL",
        description="Create collection indexes",
    ),
    Permission.MONGO_DROP_INDEX: PermissionMetadata(
        code=Permission.MONGO_DROP_INDEX,
        label="Drop Index",
        category="Schema / DDL",
        description="Drop collection indexes",
    ),
    Permission.RUN_COMMAND: PermissionMetadata(
        code=Permission.RUN_COMMAND,
        label="Run Database Command",
        category="Admin",
        description="Execute arbitrary MongoDB runCommand calls",
    ),
}

_DB_PERMISSIONS: dict[DatabaseType, list[Permission]] = {
    DatabaseType.SQLITE: [
        Permission.SELECT,
        Permission.PRAGMA_READ,
        Permission.EXPLAIN,
        Permission.INSERT,
        Permission.UPDATE,
        Permission.DELETE,
        Permission.CREATE_TABLE,
        Permission.ALTER_TABLE,
        Permission.DROP_TABLE,
        Permission.CREATE_VIEW,
        Permission.DROP_VIEW,
        Permission.CREATE_INDEX,
        Permission.DROP_INDEX,
        Permission.PRAGMA_WRITE,
        Permission.ATTACH_DATABASE,
        Permission.VACUUM,
    ],
    DatabaseType.POSTGRESQL: [
        Permission.SELECT,
        Permission.SHOW_METADATA,
        Permission.EXPLAIN,
        Permission.INSERT,
        Permission.UPDATE,
        Permission.DELETE,
        Permission.MERGE,
        Permission.TRUNCATE,
        Permission.COPY,
        Permission.CREATE_TABLE,
        Permission.ALTER_TABLE,
        Permission.DROP_TABLE,
        Permission.CREATE_VIEW,
        Permission.DROP_VIEW,
        Permission.CREATE_INDEX,
        Permission.DROP_INDEX,
        Permission.CREATE_SCHEMA,
        Permission.DROP_SCHEMA,
        Permission.CREATE_DATABASE,
        Permission.DROP_DATABASE,
        Permission.CALL_PROCEDURE,
        Permission.VACUUM,
        Permission.GRANT_REVOKE,
    ],
    DatabaseType.MYSQL: [
        Permission.SELECT,
        Permission.SHOW_METADATA,
        Permission.DESCRIBE_METADATA,
        Permission.EXPLAIN,
        Permission.INSERT,
        Permission.UPDATE,
        Permission.DELETE,
        Permission.TRUNCATE,
        Permission.CREATE_TABLE,
        Permission.ALTER_TABLE,
        Permission.DROP_TABLE,
        Permission.CREATE_VIEW,
        Permission.DROP_VIEW,
        Permission.CREATE_INDEX,
        Permission.DROP_INDEX,
        Permission.CREATE_DATABASE,
        Permission.DROP_DATABASE,
        Permission.USE_CONTEXT,
        Permission.CALL_PROCEDURE,
        Permission.GRANT_REVOKE,
    ],
    DatabaseType.SNOWFLAKE: [
        Permission.SELECT,
        Permission.SHOW_METADATA,
        Permission.DESCRIBE_METADATA,
        Permission.EXPLAIN,
        Permission.INSERT,
        Permission.UPDATE,
        Permission.DELETE,
        Permission.MERGE,
        Permission.TRUNCATE,
        Permission.COPY,
        Permission.CREATE_TABLE,
        Permission.ALTER_TABLE,
        Permission.DROP_TABLE,
        Permission.CREATE_VIEW,
        Permission.DROP_VIEW,
        Permission.CREATE_SCHEMA,
        Permission.DROP_SCHEMA,
        Permission.CREATE_DATABASE,
        Permission.DROP_DATABASE,
        Permission.CREATE_STAGE,
        Permission.USE_CONTEXT,
        Permission.CALL_PROCEDURE,
        Permission.GRANT_REVOKE,
    ],
    DatabaseType.MSSQL: [
        Permission.SELECT,
        Permission.EXPLAIN,
        Permission.INSERT,
        Permission.UPDATE,
        Permission.DELETE,
        Permission.MERGE,
        Permission.TRUNCATE,
        Permission.CREATE_TABLE,
        Permission.ALTER_TABLE,
        Permission.DROP_TABLE,
        Permission.CREATE_VIEW,
        Permission.DROP_VIEW,
        Permission.CREATE_INDEX,
        Permission.DROP_INDEX,
        Permission.CREATE_SCHEMA,
        Permission.DROP_SCHEMA,
        Permission.CREATE_DATABASE,
        Permission.DROP_DATABASE,
        Permission.USE_CONTEXT,
        Permission.EXEC_PROCEDURE,
        Permission.GRANT_REVOKE,
    ],
    DatabaseType.MONGODB: [
        Permission.FIND,
        Permission.AGGREGATE,
        Permission.COUNT,
        Permission.DISTINCT,
        Permission.LIST_COLLECTIONS,
        Permission.MONGO_INSERT,
        Permission.MONGO_UPDATE,
        Permission.MONGO_DELETE,
        Permission.CREATE_COLLECTION,
        Permission.DROP_COLLECTION,
        Permission.MONGO_CREATE_INDEX,
        Permission.MONGO_DROP_INDEX,
        Permission.RUN_COMMAND,
    ],
}

_SQLGLOT_DIALECT: dict[DatabaseType, str] = {
    DatabaseType.SQLITE: "sqlite",
    DatabaseType.POSTGRESQL: "postgres",
    DatabaseType.MYSQL: "mysql",
    DatabaseType.SNOWFLAKE: "snowflake",
    DatabaseType.MSSQL: "tsql",
}

_MONGO_OP_PERMISSIONS: dict[str, Permission] = {
    "find": Permission.FIND,
    "aggregate": Permission.AGGREGATE,
    "count": Permission.COUNT,
    "count_documents": Permission.COUNT,
    "distinct": Permission.DISTINCT,
    "list_collections": Permission.LIST_COLLECTIONS,
    "insert_one": Permission.MONGO_INSERT,
    "insert_many": Permission.MONGO_INSERT,
    "update_one": Permission.MONGO_UPDATE,
    "update_many": Permission.MONGO_UPDATE,
    "replace_one": Permission.MONGO_UPDATE,
    "delete_one": Permission.MONGO_DELETE,
    "delete_many": Permission.MONGO_DELETE,
    "create_collection": Permission.CREATE_COLLECTION,
    "drop_collection": Permission.DROP_COLLECTION,
    "create_index": Permission.MONGO_CREATE_INDEX,
    "drop_index": Permission.MONGO_DROP_INDEX,
    "command": Permission.RUN_COMMAND,
}


def get_permissions_for_db_type(db_type: DatabaseType) -> list[PermissionMetadata]:
    """Return ordered permission metadata items valid for the given database engine."""
    return [_PERMISSION_META[p] for p in _DB_PERMISSIONS[db_type]]


def get_readonly_permissions(db_type: DatabaseType) -> list[Permission]:
    """Return the read-only subset of permissions for the given database engine."""
    return [meta.code for meta in get_permissions_for_db_type(db_type) if meta.category == "Read"]


def get_readwrite_permissions(db_type: DatabaseType) -> list[Permission]:
    """Return read + write (DML) permissions without DDL/Admin for the given engine."""
    return [
        meta.code
        for meta in get_permissions_for_db_type(db_type)
        if meta.category in ("Read", "Write")
    ]


@dataclass(frozen=True)
class PolicyDecision:
    """Result of evaluating a database operation against an AccessGrant."""

    allowed: bool
    reason: str
    required_permissions: list[Permission]


def _normalize_db_name(name: str) -> str:
    return name.strip().strip('"').strip("`").strip("[]").lower()


def _is_database_allowed(grant: AccessGrant, database: str) -> bool:
    if grant.access_level == AccessLevel.ALL:
        return True
    target = _normalize_db_name(database)
    allowed = {_normalize_db_name(db) for db in grant.allowed_databases}
    return target in allowed


_READONLY_PRAGMAS = {
    "table_info",
    "table_xinfo",
    "table_list",
    "database_list",
    "index_list",
    "index_info",
    "index_xinfo",
    "foreign_key_list",
    "pragma_list",
    "collation_list",
    "function_list",
    "module_list",
    "compile_options",
}


class PolicyEngine:
    """Validates SQL and MongoDB operations against an active AccessGrant."""

    def check_database_access(self, grant: AccessGrant, database: str) -> PolicyDecision:
        """Check whether an agent may inspect or target a specific database."""
        if grant.revoked or grant.access_level == AccessLevel.DENIED:
            return PolicyDecision(False, "Access grant is revoked or denied.", [])
        if grant.access_level == AccessLevel.ALL:
            return PolicyDecision(True, "Full access granted.", [])
        if not _is_database_allowed(grant, database):
            return PolicyDecision(
                False,
                f"Access to database '{database}' was not granted by the owner.",
                [],
            )
        return PolicyDecision(True, "Database access allowed.", [])

    def check_sql(self, grant: AccessGrant, database: str, sql: str) -> PolicyDecision:
        """Parse and validate every statement in a SQL payload against grant rules."""
        db_check = self.check_database_access(grant, database)
        if not db_check.allowed:
            return db_check

        if grant.access_level == AccessLevel.ALL:
            return PolicyDecision(True, "Full access granted.", [])

        if grant.db_type == DatabaseType.MONGODB:
            return PolicyDecision(
                False,
                "SQL execution is not supported for MongoDB connections.",
                [],
            )

        stripped = sql.strip()
        if not stripped:
            return PolicyDecision(False, "Empty SQL query.", [])

        dialect = _SQLGLOT_DIALECT[grant.db_type]
        try:
            statements = sqlglot.parse(stripped, read=dialect)
        except sqlglot.errors.ParseError as exc:
            # Check a small set of dialect-specific metadata/explain commands if sqlglot fails.
            fallback_perm = self._classify_fallback_command(stripped, grant.db_type)
            if fallback_perm is None:
                return PolicyDecision(
                    False,
                    f"Blocked unrecognized or unparseable SQL statement: {exc}",
                    [],
                )
            if fallback_perm not in grant.allowed_permissions:
                return PolicyDecision(
                    False,
                    f"Missing permission '{fallback_perm.value}' for statement.",
                    [fallback_perm],
                )
            return PolicyDecision(True, "Allowed by fallback metadata rule.", [fallback_perm])

        statements = [stmt for stmt in statements if stmt is not None]
        if not statements:
            return PolicyDecision(False, "No SQL statements found.", [])

        required: list[Permission] = []
        for stmt in statements:
            cross_db_err = self._check_cross_database_refs(stmt, grant, database)
            if cross_db_err:
                return PolicyDecision(False, cross_db_err, [])

            stmt_perms, unknown_reason = self._classify_statement(stmt, grant.db_type)
            if unknown_reason:
                return PolicyDecision(False, unknown_reason, [])
            for perm in stmt_perms:
                if perm not in required:
                    required.append(perm)

        missing = [p for p in required if p not in grant.allowed_permissions]
        if missing:
            missing_names = ", ".join(p.value for p in missing)
            return PolicyDecision(
                False,
                f"Permission denied: missing {missing_names}.",
                required,
            )

        return PolicyDecision(True, "Allowed.", required)

    def check_mongodb(self, grant: AccessGrant, database: str, operation: str) -> PolicyDecision:
        """Validate a MongoDB operation against grant rules."""
        db_check = self.check_database_access(grant, database)
        if not db_check.allowed:
            return db_check

        if grant.access_level == AccessLevel.ALL:
            return PolicyDecision(True, "Full access granted.", [])

        op_norm = operation.strip().lower()
        required_perm = _MONGO_OP_PERMISSIONS.get(op_norm)
        if required_perm is None:
            return PolicyDecision(
                False,
                f"Blocked unknown MongoDB operation '{operation}'.",
                [],
            )

        if required_perm not in grant.allowed_permissions:
            return PolicyDecision(
                False,
                f"Permission denied: missing {required_perm.value} for '{operation}'.",
                [required_perm],
            )
        return PolicyDecision(True, "Allowed.", [required_perm])

    def _check_cross_database_refs(
        self, stmt: exp.Expression, grant: AccessGrant, active_database: str
    ) -> str | None:
        allowed_dbs = {_normalize_db_name(db) for db in grant.allowed_databases}
        allowed_dbs.add(_normalize_db_name(active_database))

        # Block USE <other_db> when <other_db> is outside allowed databases.
        if isinstance(stmt, exp.Use):
            target = stmt.this
            if target is not None:
                target_name = _normalize_db_name(target.name)
                if target_name and target_name not in allowed_dbs:
                    return f"Cross-database USE '{target.name}' is not allowed."

        # Check explicit 3-part catalog.schema.table (or 2-part db.table on SQLite/MySQL).
        for table in stmt.find_all(exp.Table):
            catalog = table.catalog
            db_part = table.db
            if catalog:
                norm_cat = _normalize_db_name(catalog)
                if norm_cat not in allowed_dbs:
                    return f"Cross-database reference to '{catalog}' is not allowed."
            elif db_part and grant.db_type in (DatabaseType.SQLITE, DatabaseType.MYSQL):
                # In SQLite, "temp" is always local; in MySQL, db.table targets another database.
                norm_db = _normalize_db_name(db_part)
                if grant.db_type == DatabaseType.SQLITE and norm_db in ("main", "temp"):
                    continue
                if norm_db not in allowed_dbs:
                    return f"Cross-database reference to '{db_part}' is not allowed."

        return None

    def _classify_statement(
        self, stmt: exp.Expression, db_type: DatabaseType
    ) -> tuple[list[Permission], str | None]:
        perms: list[Permission] = []

        # Collect nested DML statements inside CTEs/subqueries (e.g. WITH d AS (DELETE ...) SELECT).
        dml_nodes = list(stmt.find_all(exp.Insert, exp.Update, exp.Delete, exp.Merge))
        for node in dml_nodes:
            if isinstance(node, exp.Insert):
                perms.append(Permission.INSERT)
            elif isinstance(node, exp.Update):
                perms.append(Permission.UPDATE)
            elif isinstance(node, exp.Delete):
                perms.append(Permission.DELETE)
            elif isinstance(node, exp.Merge):
                perms.append(Permission.MERGE)

        # Also check if top-level or nested SELECT exists.
        if isinstance(stmt, (exp.Select, exp.Union, exp.Subquery)) or (
            isinstance(stmt, (exp.Insert, exp.Update, exp.Delete, exp.Merge))
            and any(stmt.find_all(exp.Select))
        ):
            if Permission.SELECT not in perms:
                perms.append(Permission.SELECT)

        if isinstance(stmt, exp.Create):
            perm, err = self._classify_create(stmt)
            if err:
                return [], err
            perms.append(perm)
        elif isinstance(stmt, exp.Drop):
            perm, err = self._classify_drop(stmt)
            if err:
                return [], err
            perms.append(perm)
        elif isinstance(stmt, exp.Alter):
            perms.append(Permission.ALTER_TABLE)
        elif isinstance(stmt, exp.TruncateTable):
            perms.append(Permission.TRUNCATE)
        elif isinstance(stmt, exp.Show):
            perms.append(Permission.SHOW_METADATA)
        elif isinstance(stmt, exp.Describe):
            perms.append(Permission.DESCRIBE_METADATA)
        elif isinstance(stmt, exp.Use):
            perms.append(Permission.USE_CONTEXT)
        elif isinstance(stmt, exp.Pragma):
            # sqlglot parses PRAGMA fn('arg') as EQ(fn, 'arg'), so inspect pragma name & syntax.
            if isinstance(stmt.this, exp.EQ):
                pragma_name = (stmt.this.this.name or "").lower()
                if pragma_name in _READONLY_PRAGMAS:
                    perms.append(Permission.PRAGMA_READ)
                else:
                    perms.append(Permission.PRAGMA_WRITE)
            else:
                perms.append(Permission.PRAGMA_READ)
        elif isinstance(stmt, exp.Attach):
            perms.append(Permission.ATTACH_DATABASE)
        elif isinstance(stmt, (exp.Grant, exp.Revoke)):
            perms.append(Permission.GRANT_REVOKE)
        elif isinstance(stmt, exp.Copy):
            perms.append(Permission.COPY)
        elif isinstance(stmt, exp.Command):
            perm = self._classify_command_expr(stmt, db_type)
            if perm is None:
                return [], f"Blocked unrecognized SQL command: {stmt.name}"
            perms.append(perm)
        elif not perms:
            # Handle EXPLAIN or other AST nodes by checking class name or SQL prefix.
            cls_name = type(stmt).__name__.lower()
            if "explain" in cls_name:
                perms.append(Permission.EXPLAIN)
            else:
                fallback = self._classify_fallback_command(stmt.sql(), db_type)
                if fallback is None:
                    return [], f"Blocked unsupported SQL statement type: {type(stmt).__name__}"
                perms.append(fallback)

        # Deduplicate preserving order
        deduped: list[Permission] = []
        for p in perms:
            if p not in deduped:
                deduped.append(p)
        return deduped, None

    @staticmethod
    def _classify_create(stmt: exp.Create) -> tuple[Permission, str | None]:
        kind = (stmt.args.get("kind") or "").upper()
        if "DATABASE" in kind:
            return Permission.CREATE_DATABASE, None
        if "SCHEMA" in kind:
            return Permission.CREATE_SCHEMA, None
        if "VIEW" in kind:
            return Permission.CREATE_VIEW, None
        if "INDEX" in kind:
            return Permission.CREATE_INDEX, None
        if "STAGE" in kind:
            return Permission.CREATE_STAGE, None
        if "TABLE" in kind or not kind:
            return Permission.CREATE_TABLE, None
        return Permission.CREATE_TABLE, f"Blocked unsupported CREATE kind '{kind}'."

    @staticmethod
    def _classify_drop(stmt: exp.Drop) -> tuple[Permission, str | None]:
        kind = (stmt.args.get("kind") or "").upper()
        if "DATABASE" in kind:
            return Permission.DROP_DATABASE, None
        if "SCHEMA" in kind:
            return Permission.DROP_SCHEMA, None
        if "VIEW" in kind:
            return Permission.DROP_VIEW, None
        if "INDEX" in kind:
            return Permission.DROP_INDEX, None
        if "TABLE" in kind or not kind:
            return Permission.DROP_TABLE, None
        return Permission.DROP_TABLE, f"Blocked unsupported DROP kind '{kind}'."

    def _classify_command_expr(self, stmt: exp.Command, db_type: DatabaseType) -> Permission | None:
        return self._classify_fallback_command(stmt.sql(), db_type)

    @staticmethod
    def _classify_fallback_command(sql_text: str, db_type: DatabaseType) -> Permission | None:
        # Reject multi-statement strings in fallback parser to prevent `; DROP ...`.
        cleaned = sql_text.strip().rstrip(";").strip()
        if ";" in cleaned:
            return None

        match = re.match(r"^([A-Za-z_]+)\b", cleaned)
        if not match:
            return None
        keyword = match.group(1).upper()

        if keyword == "EXPLAIN":
            return Permission.EXPLAIN
        if keyword in ("SHOW", "LIST"):
            return Permission.SHOW_METADATA
        if keyword in ("DESCRIBE", "DESC"):
            return Permission.DESCRIBE_METADATA
        if keyword == "VACUUM":
            return Permission.VACUUM
        if keyword == "CALL":
            return Permission.CALL_PROCEDURE
        if keyword in ("EXEC", "EXECUTE"):
            return Permission.EXEC_PROCEDURE
        if keyword == "USE":
            return Permission.USE_CONTEXT
        if keyword == "TRUNCATE":
            return Permission.TRUNCATE
        if keyword == "COPY":
            return Permission.COPY
        if keyword == "ATTACH" and db_type == DatabaseType.SQLITE:
            return Permission.ATTACH_DATABASE
        return None
