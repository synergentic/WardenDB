"""Tests for database-specific permission catalogs and SQL/MongoDB policy enforcement."""

from __future__ import annotations

from wardendb.models import AccessGrant, AccessLevel, DatabaseType, Permission
from wardendb.security.policy import PolicyEngine, get_permissions_for_db_type


def _make_grant(
    db_type: DatabaseType = DatabaseType.SNOWFLAKE,
    access_level: AccessLevel = AccessLevel.LIMITED,
    allowed_databases: list[str] | None = None,
    allowed_permissions: list[Permission] | None = None,
    revoked: bool = False,
) -> AccessGrant:
    return AccessGrant(
        agent_name="Gemini",
        connection_id="conn-1",
        connection_name="xyz",
        db_type=db_type,
        access_level=access_level,
        allowed_databases=["ANALYTICS"] if allowed_databases is None else allowed_databases,
        allowed_permissions=[Permission.SELECT]
        if allowed_permissions is None
        else allowed_permissions,
        revoked=revoked,
    )


def test_permission_catalog_differs_by_engine() -> None:
    sf_codes = {m.code for m in get_permissions_for_db_type(DatabaseType.SNOWFLAKE)}
    sqlite_codes = {m.code for m in get_permissions_for_db_type(DatabaseType.SQLITE)}
    mongo_codes = {m.code for m in get_permissions_for_db_type(DatabaseType.MONGODB)}

    assert Permission.CREATE_STAGE in sf_codes
    assert Permission.CREATE_SCHEMA in sf_codes
    assert Permission.CREATE_STAGE not in sqlite_codes
    assert Permission.PRAGMA_READ in sqlite_codes
    assert Permission.FIND in mongo_codes
    assert Permission.SELECT not in mongo_codes


def test_allow_all_bypasses_limited_checks() -> None:
    engine = PolicyEngine()
    grant = _make_grant(access_level=AccessLevel.ALL, allowed_databases=[], allowed_permissions=[])
    assert engine.check_sql(grant, "OTHER_DB", "DROP TABLE users").allowed is True
    assert engine.check_sql(grant, "ANALYTICS", "SELECT 1; DELETE FROM logs").allowed is True


def test_revoked_and_denied_grants_block_all() -> None:
    engine = PolicyEngine()
    revoked = _make_grant(revoked=True, access_level=AccessLevel.ALL)
    denied = _make_grant(access_level=AccessLevel.DENIED)
    assert engine.check_sql(revoked, "ANALYTICS", "SELECT 1").allowed is False
    assert engine.check_sql(denied, "ANALYTICS", "SELECT 1").allowed is False


def test_database_allowlist_enforced() -> None:
    engine = PolicyEngine()
    grant = _make_grant(allowed_databases=["ANALYTICS"])
    assert engine.check_sql(grant, "analytics", "SELECT 1").allowed is True
    res = engine.check_sql(grant, "SECRET_DB", "SELECT 1")
    assert res.allowed is False
    assert "not granted" in res.reason.lower()


def test_sql_operations_enforced() -> None:
    engine = PolicyEngine()
    grant = _make_grant(
        db_type=DatabaseType.POSTGRESQL,
        allowed_databases=["app"],
        allowed_permissions=[Permission.SELECT, Permission.INSERT, Permission.CREATE_TABLE],
    )

    assert engine.check_sql(grant, "app", "SELECT * FROM users").allowed is True
    assert engine.check_sql(grant, "app", "INSERT INTO users (name) VALUES ('a')").allowed is True
    assert engine.check_sql(grant, "app", "CREATE TABLE items (id INT)").allowed is True

    upd = engine.check_sql(grant, "app", "UPDATE users SET name = 'b'")
    assert upd.allowed is False
    assert Permission.UPDATE in upd.required_permissions

    dlt = engine.check_sql(grant, "app", "DELETE FROM users")
    assert dlt.allowed is False
    assert Permission.DELETE in dlt.required_permissions

    cs = engine.check_sql(grant, "app", "CREATE SCHEMA billing")
    assert cs.allowed is False
    assert Permission.CREATE_SCHEMA in cs.required_permissions

    cd = engine.check_sql(grant, "app", "CREATE DATABASE newdb")
    assert cd.allowed is False
    assert Permission.CREATE_DATABASE in cd.required_permissions


def test_multi_statement_and_cte_and_cross_db_blocked() -> None:
    engine = PolicyEngine()
    grant = _make_grant(
        db_type=DatabaseType.POSTGRESQL,
        allowed_databases=["sales"],
        allowed_permissions=[Permission.SELECT],
    )

    multi = engine.check_sql(grant, "sales", "SELECT 1; DROP TABLE orders;")
    assert multi.allowed is False
    assert Permission.DROP_TABLE in multi.required_permissions

    cte_write = engine.check_sql(
        grant,
        "sales",
        "WITH removed AS (DELETE FROM orders RETURNING *) SELECT * FROM removed",
    )
    assert cte_write.allowed is False
    assert Permission.DELETE in cte_write.required_permissions

    cross_db = engine.check_sql(grant, "sales", "SELECT * FROM secret_db.public.users")
    assert cross_db.allowed is False
    assert "cross-database" in cross_db.reason.lower()


def test_sqlite_pragma_read_vs_write() -> None:
    engine = PolicyEngine()
    grant = _make_grant(
        db_type=DatabaseType.SQLITE,
        allowed_databases=["main"],
        allowed_permissions=[Permission.SELECT, Permission.PRAGMA_READ],
    )
    assert engine.check_sql(grant, "main", "PRAGMA table_info('users')").allowed is True
    assert engine.check_sql(grant, "main", "PRAGMA journal_mode = WAL").allowed is False


def test_mongodb_policy_enforcement() -> None:
    engine = PolicyEngine()
    grant = _make_grant(
        db_type=DatabaseType.MONGODB,
        allowed_databases=["shop"],
        allowed_permissions=[Permission.FIND, Permission.AGGREGATE],
    )
    assert engine.check_mongodb(grant, "shop", "find").allowed is True
    assert engine.check_mongodb(grant, "shop", "aggregate").allowed is True
    assert engine.check_mongodb(grant, "shop", "insert_one").allowed is False
    assert engine.check_mongodb(grant, "shop", "drop_collection").allowed is False
    assert engine.check_mongodb(grant, "other_db", "find").allowed is False
    assert engine.check_mongodb(grant, "shop", "mystery_op").allowed is False
