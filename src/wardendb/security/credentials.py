"""Secure credential storage using OS keyring with Fernet encrypted file fallback."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import keyring
from cryptography.fernet import Fernet, InvalidToken
from keyring.errors import KeyringError, NoKeyringError

from wardendb.models import ConnectionSecret

SERVICE_NAME = "WardenDB"


class CredentialStore:
    """Stores ConnectionSecret objects in OS keyring or encrypted local vault."""

    def __init__(self, config_dir: Path, force_file_backend: bool = False) -> None:
        self.config_dir = config_dir
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self._vault_path = self.config_dir / "secrets.enc"
        self._key_path = self.config_dir / ".vault.key"
        self._lock = threading.RLock()
        self._force_file_backend = force_file_backend
        self._keyring_available = False if force_file_backend else self._probe_keyring()

    @staticmethod
    def _probe_keyring() -> bool:
        try:
            backend = keyring.get_keyring()
            name = type(backend).__name__.lower()
            if "fail" in name or "null" in name or "chainer" in name:
                # ChainerKeyring may still have working sub-backends; probe read.
                if "fail" in name or "null" in name:
                    return False
            keyring.get_password(SERVICE_NAME, "__wardendb_probe__")
            return True
        except (NoKeyringError, KeyringError, Exception):
            return False

    @property
    def using_keyring(self) -> bool:
        """Whether OS keyring is active instead of encrypted file fallback."""
        return self._keyring_available

    def _get_fernet(self) -> Fernet:
        env_key = os.environ.get("WARDENDB_SECRET_KEY")
        if env_key:
            key_bytes = env_key.encode("utf-8")
        elif self._key_path.exists():
            key_bytes = self._key_path.read_bytes().strip()
        else:
            key_bytes = Fernet.generate_key()
            self._key_path.write_bytes(key_bytes)
            try:
                os.chmod(self._key_path, 0o600)
            except OSError:
                pass
        return Fernet(key_bytes)

    def _read_vault(self) -> dict[str, dict]:
        if not self._vault_path.exists():
            return {}
        try:
            raw = self._vault_path.read_bytes()
            decrypted = self._get_fernet().decrypt(raw)
            data = json.loads(decrypted.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except (InvalidToken, json.JSONDecodeError, OSError):
            return {}

    def _write_vault(self, data: dict[str, dict]) -> None:
        payload = json.dumps(data).encode("utf-8")
        encrypted = self._get_fernet().encrypt(payload)
        tmp = self._vault_path.with_suffix(".tmp")
        tmp.write_bytes(encrypted)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(self._vault_path)

    def set_secret(self, secret_ref: str, secret: ConnectionSecret) -> None:
        """Persist a ConnectionSecret under secret_ref."""
        payload = secret.model_dump_json(exclude_none=True)
        with self._lock:
            if self._keyring_available:
                try:
                    keyring.set_password(SERVICE_NAME, secret_ref, payload)
                    return
                except (NoKeyringError, KeyringError, Exception):
                    self._keyring_available = False

            vault = self._read_vault()
            vault[secret_ref] = json.loads(payload)
            self._write_vault(vault)

    def get_secret(self, secret_ref: str | None) -> ConnectionSecret:
        """Retrieve a ConnectionSecret, returning an empty secret if absent."""
        if not secret_ref:
            return ConnectionSecret()

        with self._lock:
            if self._keyring_available:
                try:
                    raw = keyring.get_password(SERVICE_NAME, secret_ref)
                    if raw:
                        return ConnectionSecret.model_validate_json(raw)
                except (NoKeyringError, KeyringError, Exception):
                    self._keyring_available = False

            vault = self._read_vault()
            entry = vault.get(secret_ref)
            if isinstance(entry, dict):
                return ConnectionSecret.model_validate(entry)
            return ConnectionSecret()

    def delete_secret(self, secret_ref: str | None) -> None:
        """Delete stored secret material for secret_ref."""
        if not secret_ref:
            return
        with self._lock:
            if self._keyring_available:
                try:
                    keyring.delete_password(SERVICE_NAME, secret_ref)
                except (NoKeyringError, KeyringError, Exception):
                    pass

            vault = self._read_vault()
            if secret_ref in vault:
                del vault[secret_ref]
                self._write_vault(vault)
