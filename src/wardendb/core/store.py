"""Persistent connection configuration store backed by JSON + CredentialStore."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from pathlib import Path

from wardendb.models import ConnectionConfig, ConnectionSecret, DatabaseType
from wardendb.security.credentials import CredentialStore


class ConnectionStore:
    """Manages non-secret connection definitions and delegates secrets to CredentialStore."""

    def __init__(self, config_dir: Path, credential_store: CredentialStore | None = None) -> None:
        self.config_dir = config_dir
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self._path = self.config_dir / "connections.json"
        self.credentials = credential_store or CredentialStore(self.config_dir)
        self._lock = threading.RLock()
        self._connections: dict[str, ConnectionConfig] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            items = raw if isinstance(raw, list) else raw.get("connections", [])
            for item in items:
                cfg = ConnectionConfig.model_validate(item)
                self._connections[cfg.id] = cfg
        except (OSError, json.JSONDecodeError, ValueError):
            self._connections = {}

    def _save(self) -> None:
        payload = [cfg.model_dump(mode="json") for cfg in self._connections.values()]
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self._path)

    def list_connections(self) -> list[ConnectionConfig]:
        """Return all configured connections sorted by name."""
        with self._lock:
            return sorted(self._connections.values(), key=lambda c: c.name.lower())

    def get_by_id(self, connection_id: str) -> ConnectionConfig | None:
        """Look up a connection by ID."""
        with self._lock:
            return self._connections.get(connection_id)

    def get_by_name(self, name: str) -> ConnectionConfig | None:
        """Look up a connection by case-insensitive name or ID."""
        needle = name.strip().lower()
        with self._lock:
            if name in self._connections:
                return self._connections[name]
            for cfg in self._connections.values():
                if cfg.name.strip().lower() == needle:
                    return cfg
        return None

    def upsert(
        self,
        config: ConnectionConfig,
        secret: ConnectionSecret | None = None,
    ) -> ConnectionConfig:
        """Create or update a connection and optionally persist new secret material."""
        with self._lock:
            existing = self._connections.get(config.id)
            for other in self._connections.values():
                if (
                    other.id != config.id
                    and other.name.strip().lower() == config.name.strip().lower()
                ):
                    raise ValueError(f"A connection named '{config.name}' already exists.")

            secret_ref = config.secret_ref or (existing.secret_ref if existing else None)
            has_secret = config.has_secret or (existing.has_secret if existing else False)

            if secret is not None and any(
                [
                    secret.password,
                    secret.private_key_path,
                    secret.private_key_passphrase,
                    secret.uri,
                ]
            ):
                secret_ref = secret_ref or f"conn_{config.id}_{uuid.uuid4().hex[:6]}"
                self.credentials.set_secret(secret_ref, secret)
                has_secret = True

            stored = config.model_copy(update={"secret_ref": secret_ref, "has_secret": has_secret})
            self._connections[stored.id] = stored
            self._save()
            return stored

    def delete(self, connection_id: str) -> bool:
        """Delete a connection and its stored secret."""
        with self._lock:
            cfg = self._connections.pop(connection_id, None)
            if cfg is None:
                return False
            self.credentials.delete_secret(cfg.secret_ref)
            self._save()
            return True

    def get_secret(self, config: ConnectionConfig) -> ConnectionSecret:
        """Retrieve secret material for the given connection."""
        return self.credentials.get_secret(config.secret_ref)

    def create_demo_sqlite_connection(self, name: str = "demo-sqlite") -> ConnectionConfig:
        """Create a ready-to-use local SQLite directory with sample databases."""
        demo_dir = self.config_dir / "demo_sqlite"
        demo_dir.mkdir(parents=True, exist_ok=True)

        sales_db = demo_dir / "sales.db"
        if not sales_db.exists():
            with sqlite3.connect(sales_db) as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS customers (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        email TEXT NOT NULL,
                        tier TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS orders (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        customer_id INTEGER NOT NULL,
                        product TEXT NOT NULL,
                        amount REAL NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    INSERT INTO customers (name, email, tier) VALUES
                        ('Ada Lovelace', 'ada@example.com', 'enterprise'),
                        ('Grace Hopper', 'grace@example.com', 'pro'),
                        ('Alan Turing', 'alan@example.com', 'starter');
                    INSERT INTO orders (customer_id, product, amount, created_at) VALUES
                        (1, 'Analytics Suite', 1200.00, '2026-12-01'),
                        (2, 'Compiler Pack', 450.50, '2026-12-03'),
                        (1, 'Data Connector', 300.00, '2026-12-05');
                    """
                )

        hr_db = demo_dir / "analytics.db"
        if not hr_db.exists():
            with sqlite3.connect(hr_db) as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS daily_metrics (
                        metric_date TEXT PRIMARY KEY,
                        active_users INTEGER NOT NULL,
                        queries_run INTEGER NOT NULL
                    );
                    INSERT INTO daily_metrics (metric_date, active_users, queries_run) VALUES
                        ('2026-12-05', 42, 310),
                        ('2026-12-06', 58, 495);
                    """
                )

        existing = self.get_by_name(name)
        if existing:
            return existing

        cfg = ConnectionConfig(
            name=name,
            db_type=DatabaseType.SQLITE,
            database=str(demo_dir),
        )
        return self.upsert(cfg)
