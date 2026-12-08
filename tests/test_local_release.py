"""Unit tests for scripts/local_release.py pure helpers."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import local_release  # noqa: E402


def test_parse_platforms_valid_and_deduped() -> None:
    assert local_release.parse_platforms("windows,macos,linux,python") == [
        "windows",
        "macos",
        "linux",
        "python",
    ]
    assert local_release.parse_platforms("  MacOS , windows , macos ") == [
        "macos",
        "windows",
    ]


def test_parse_platforms_rejects_empty_and_unknown() -> None:
    with pytest.raises(ValueError, match="empty"):
        local_release.parse_platforms(" , ")
    with pytest.raises(ValueError, match="Unknown platform"):
        local_release.parse_platforms("windows,freebsd")


def test_is_prerelease_tag() -> None:
    assert local_release.is_prerelease_tag("dev-latest") is True
    assert local_release.is_prerelease_tag("v0.1.0-beta.1") is True
    assert local_release.is_prerelease_tag("v0.1.0-alpha.2") is True
    assert local_release.is_prerelease_tag("v0.1.0-rc1") is True
    assert local_release.is_prerelease_tag("v0.1.0-dev") is True
    assert local_release.is_prerelease_tag("v0.1.0") is False


def test_compute_version_env() -> None:
    rel_env = local_release.compute_version_env("v0.2.0-beta.1", "beta", "abcdef12345")
    assert rel_env == {"WARDENDB_COMMIT": "abcdef1", "WARDENDB_TAG": "v0.2.0-beta.1"}

    dev_env = local_release.compute_version_env("dev-latest", "dev", "123456789")
    assert dev_env == {"WARDENDB_COMMIT": "1234567", "WARDENDB_BRANCH": "dev"}

    none_env = local_release.compute_version_env(None, "main", "deadbeef")
    assert none_env == {"WARDENDB_COMMIT": "deadbee", "WARDENDB_BRANCH": "main"}


def test_parse_fenrir_codesign_status_states() -> None:
    ready_payload = json.dumps(
        {
            "service": {
                "token_present": True,
                "token_serial": "34810085",
                "latched": False,
                "certificate_expired": False,
                "certificate_days_remaining": 217,
                "problems": [],
            }
        }
    )
    ok, msg = local_release.parse_fenrir_codesign_status(ready_payload)
    assert ok is True
    assert "34810085" in msg
    assert "217d" in msg

    for bad_fields, expected in (
        ({"token_present": False}, "not present"),
        ({"latched": True, "latch": "PIN lock"}, "latched"),
        ({"certificate_expired": True}, "expired"),
        ({"problems": ["daemon warning"]}, "problems"),
    ):
        svc = {
            "token_present": True,
            "latched": False,
            "certificate_expired": False,
            "problems": [],
            **bad_fields,
        }
        bad_ok, bad_msg = local_release.parse_fenrir_codesign_status(json.dumps({"service": svc}))
        assert bad_ok is False
        assert expected in bad_msg

    invalid_ok, invalid_msg = local_release.parse_fenrir_codesign_status("{bad json")
    assert invalid_ok is False
    assert "Invalid JSON" in invalid_msg


def test_write_sha256sums_sorted_and_excludes_self(tmp_path: Path) -> None:
    (tmp_path / "b-file.zip").write_bytes(b"bravo")
    (tmp_path / "a-file.exe").write_bytes(b"alpha")
    (tmp_path / "SHA256SUMS.txt").write_text("stale\n", encoding="utf-8")

    out = local_release.write_sha256sums(tmp_path)
    assert out == tmp_path / "SHA256SUMS.txt"
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines == [
        f"{hashlib.sha256(b'alpha').hexdigest()}  a-file.exe",
        f"{hashlib.sha256(b'bravo').hexdigest()}  b-file.zip",
    ]
