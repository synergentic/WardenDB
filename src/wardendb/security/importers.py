"""Importers for existing local database credential/config files."""

from __future__ import annotations

import configparser
import os
import sys
import tomllib
from pathlib import Path

from wardendb.models import ConnectionConfig, ConnectionSecret, DatabaseType


def import_snowflake_connections(
    path: Path | None = None,
) -> list[tuple[ConnectionConfig, ConnectionSecret]]:
    """Import connections from Snowflake CLI ~/.snowflake/connections.toml."""
    target = path or (Path.home() / ".snowflake" / "connections.toml")
    if not target.exists():
        return []

    results: list[tuple[ConnectionConfig, ConnectionSecret]] = []
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []

    for name, raw in data.items():
        if not isinstance(raw, dict):
            continue
        account = raw.get("account") or raw.get("accountname")
        if not account and not raw.get("user"):
            continue
        password = raw.get("password")
        key_path = raw.get("private_key_path") or raw.get("private_key_file")
        passphrase = raw.get("private_key_passphrase")
        has_secret = bool(password or key_path or passphrase)

        conn = ConnectionConfig(
            name=str(name),
            db_type=DatabaseType.SNOWFLAKE,
            account=str(account) if account else None,
            username=str(raw["user"]) if raw.get("user") else None,
            warehouse=str(raw["warehouse"]) if raw.get("warehouse") else None,
            role=str(raw["role"]) if raw.get("role") else None,
            authenticator=str(raw["authenticator"]) if raw.get("authenticator") else None,
            database=str(raw["database"]) if raw.get("database") else None,
            has_secret=has_secret,
        )
        secret = ConnectionSecret(
            password=str(password) if password else None,
            private_key_path=str(key_path) if key_path else None,
            private_key_passphrase=str(passphrase) if passphrase else None,
        )
        results.append((conn, secret))
    return results


def import_snowsql_connections(
    path: Path | None = None,
) -> list[tuple[ConnectionConfig, ConnectionSecret]]:
    """Import connections from ~/.snowsql/config."""
    target = path or (Path.home() / ".snowsql" / "config")
    if not target.exists():
        return []

    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(target, encoding="utf-8")
    except (OSError, configparser.Error):
        return []

    results: list[tuple[ConnectionConfig, ConnectionSecret]] = []
    for section in parser.sections():
        if not section.startswith("connections."):
            continue
        name = section.removeprefix("connections.")
        sec = parser[section]
        account = sec.get("accountname") or sec.get("account")
        username = sec.get("username") or sec.get("user")
        password = sec.get("password")
        if not account and not username:
            continue
        conn = ConnectionConfig(
            name=name,
            db_type=DatabaseType.SNOWFLAKE,
            account=account,
            username=username,
            warehouse=sec.get("warehousename") or sec.get("warehouse"),
            role=sec.get("rolename") or sec.get("role"),
            authenticator=sec.get("authenticator"),
            database=sec.get("dbname") or sec.get("database"),
            has_secret=bool(password),
        )
        secret = ConnectionSecret(password=password)
        results.append((conn, secret))
    return results


def import_pgpass(
    path: Path | None = None,
) -> list[tuple[ConnectionConfig, ConnectionSecret]]:
    """Import PostgreSQL connections from ~/.pgpass or %APPDATA%/postgresql/pgpass.conf."""
    if path is not None:
        target = path
    elif sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        target = base / "postgresql" / "pgpass.conf"
    else:
        target = Path.home() / ".pgpass"

    if not target.exists():
        return []

    results: list[tuple[ConnectionConfig, ConnectionSecret]] = []
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = _split_pgpass_line(stripped)
        if len(parts) != 5:
            continue
        host, port_str, database, username, password = parts
        port = int(port_str) if port_str.isdigit() else 5432
        db_val = None if database == "*" else database
        host_val = "localhost" if host == "*" else host
        user_val = None if username == "*" else username
        name = f"pg-{host_val}-{db_val or idx}"
        conn = ConnectionConfig(
            name=name,
            db_type=DatabaseType.POSTGRESQL,
            host=host_val,
            port=port,
            database=db_val or "postgres",
            username=user_val,
            has_secret=bool(password),
        )
        secret = ConnectionSecret(password=password)
        results.append((conn, secret))
    return results


def _split_pgpass_line(line: str) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    escaped = False
    for ch in line:
        if escaped:
            current.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == ":":
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return parts


def import_my_cnf(
    path: Path | None = None,
) -> list[tuple[ConnectionConfig, ConnectionSecret]]:
    """Import MySQL connections from ~/.my.cnf."""
    target = path or (Path.home() / ".my.cnf")
    if not target.exists():
        return []

    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(target, encoding="utf-8")
    except (OSError, configparser.Error):
        return []

    results: list[tuple[ConnectionConfig, ConnectionSecret]] = []
    for section in parser.sections():
        if not section.lower().startswith("client"):
            continue
        sec = parser[section]
        user = sec.get("user")
        host = sec.get("host", "localhost")
        if not user and not sec.get("host"):
            continue
        port_raw = sec.get("port", "3306")
        port = int(port_raw) if port_raw.isdigit() else 3306
        password = sec.get("password")
        suffix = section.removeprefix("client").lstrip("-_.")
        name = f"mysql-{suffix or host}"
        conn = ConnectionConfig(
            name=name,
            db_type=DatabaseType.MYSQL,
            host=host,
            port=port,
            username=user,
            database=sec.get("database"),
            has_secret=bool(password),
        )
        secret = ConnectionSecret(password=password)
        results.append((conn, secret))
    return results


def discover_local_imports() -> dict[str, list[tuple[ConnectionConfig, ConnectionSecret]]]:
    """Scan all supported local configuration files safely."""
    return {
        "snowflake_toml": import_snowflake_connections(),
        "snowsql": import_snowsql_connections(),
        "pgpass": import_pgpass(),
        "my_cnf": import_my_cnf(),
    }
