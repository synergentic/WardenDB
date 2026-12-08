"""Tests for encrypted credential storage, ConnectionStore, and local config importers."""

from __future__ import annotations

from pathlib import Path

from wardendb.core.store import ConnectionStore
from wardendb.models import ConnectionConfig, ConnectionSecret, DatabaseType
from wardendb.security.credentials import CredentialStore
from wardendb.security.importers import (
    import_my_cnf,
    import_pgpass,
    import_snowflake_connections,
    import_snowsql_connections,
)


def test_credential_store_encrypted_vault_and_connection_store(tmp_path: Path) -> None:
    cred_store = CredentialStore(tmp_path, force_file_backend=True)
    store = ConnectionStore(tmp_path, credential_store=cred_store)

    saved = store.upsert(
        ConnectionConfig(
            name="xyz",
            db_type=DatabaseType.SNOWFLAKE,
            account="myacct",
            username="owner",
        ),
        ConnectionSecret(password="super-secret-pw"),
    )

    assert saved.has_secret is True
    assert saved.secret_ref is not None

    # Ensure plaintext password is NOT written to connections.json
    raw_json = (tmp_path / "connections.json").read_text(encoding="utf-8")
    assert "super-secret-pw" not in raw_json

    # Reload from disk and verify secret decrypts cleanly
    reloaded = ConnectionStore(
        tmp_path, credential_store=CredentialStore(tmp_path, force_file_backend=True)
    )
    loaded_cfg = reloaded.get_by_name("xyz")
    assert loaded_cfg is not None
    assert reloaded.get_secret(loaded_cfg).password == "super-secret-pw"

    assert reloaded.delete(loaded_cfg.id) is True
    assert reloaded.get_secret(loaded_cfg).password is None


def test_local_config_importers(tmp_path: Path) -> None:
    sf_toml = tmp_path / "connections.toml"
    sf_toml.write_text(
        '[xyz]\naccount = "org-acct"\nuser = "jane"\npassword = "p1"\nwarehouse = "WH"\n',
        encoding="utf-8",
    )
    sf_res = import_snowflake_connections(sf_toml)
    assert len(sf_res) == 1
    assert sf_res[0][0].name == "xyz"
    assert sf_res[0][0].account == "org-acct"
    assert sf_res[0][1].password == "p1"

    snowsql_cfg = tmp_path / "snowsql_config"
    snowsql_cfg.write_text(
        "[connections.prod]\naccountname = acct2\nusername = bob\npassword = p2\n",
        encoding="utf-8",
    )
    ss_res = import_snowsql_connections(snowsql_cfg)
    assert len(ss_res) == 1
    assert ss_res[0][0].name == "prod"

    pgpass = tmp_path / "pgpass"
    pgpass.write_text("db.local:5432:orders:postgres:pg\\:secret\n", encoding="utf-8")
    pg_res = import_pgpass(pgpass)
    assert len(pg_res) == 1
    assert pg_res[0][0].database == "orders"
    assert pg_res[0][1].password == "pg:secret"

    my_cnf = tmp_path / ".my.cnf"
    my_cnf.write_text("[client]\nhost=127.0.0.1\nuser=admin\npassword=mypw\n", encoding="utf-8")
    my_res = import_my_cnf(my_cnf)
    assert len(my_res) == 1
    assert my_res[0][0].username == "admin"
    assert my_res[0][1].password == "mypw"
