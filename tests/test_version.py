"""Tests for branch-aware version resolution, PEP 440 ordering, and release helpers."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from packaging.version import Version

from wardendb.version import GitMetadata, resolve_version_info

_RELEASE_PATH = Path(__file__).resolve().parent.parent / "scripts" / "release.py"
_SPEC = importlib.util.spec_from_file_location("release_helper", _RELEASE_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_RELEASE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_RELEASE)


def _setup_version_toml(tmp_path: Path, base: str = "0.1.0") -> None:
    (tmp_path / "version.toml").write_text(f'[version]\nbase = "{base}"\n', encoding="utf-8")


def test_dev_branch_clean_and_dirty(tmp_path: Path) -> None:
    _setup_version_toml(tmp_path, "0.1.0")
    clean = resolve_version_info(
        root=tmp_path,
        env={},
        git_info=GitMetadata(branch="dev", commit="d4b8e27", commits_ahead=4, dirty=False),
    )
    assert clean.channel == "dev"
    assert clean.display == "v0.1.0-dev+d4b8e27"
    assert clean.pep440 == "0.1.0.dev4+gd4b8e27"
    assert clean.pep440_clean == "0.1.0.dev4+gd4b8e27"

    dirty = resolve_version_info(
        root=tmp_path,
        env={},
        git_info=GitMetadata(branch="dev", commit="d4b8e27", commits_ahead=4, dirty=True),
    )
    assert dirty.display == "v0.1.0-dev+d4b8e27-dirty"
    assert dirty.pep440 == "0.1.0.dev4+gd4b8e27.dirty"
    assert dirty.pep440_clean == "0.1.0.dev4+gd4b8e27"


def test_feature_branch_maps_to_dev_channel(tmp_path: Path) -> None:
    _setup_version_toml(tmp_path, "0.1.0")
    feat = resolve_version_info(
        root=tmp_path,
        env={},
        git_info=GitMetadata(
            branch="feat/snowflake-sso", commit="abc1234", commits_ahead=2, dirty=False
        ),
    )
    assert feat.channel == "dev"
    assert feat.display == "v0.1.0-dev+abc1234"
    assert feat.pep440 == "0.1.0.dev2+gabc1234"


def test_beta_branch_tagged_and_untagged(tmp_path: Path) -> None:
    _setup_version_toml(tmp_path, "0.1.0")
    beta1 = resolve_version_info(
        root=tmp_path,
        env={},
        git_info=GitMetadata(
            branch="beta",
            commit="111aaaa",
            head_tags=("v0.1.0-beta.1",),
            merged_beta_numbers=(1,),
            commits_ahead=0,
            dirty=False,
        ),
    )
    assert beta1.channel == "beta"
    assert beta1.display == "v0.1.0-beta.1"
    assert beta1.pep440 == "0.1.0b1"

    beta2_tagged = resolve_version_info(
        root=tmp_path,
        env={},
        git_info=GitMetadata(
            branch="beta",
            commit="222bbbb",
            head_tags=("v0.1.0-beta.2",),
            merged_beta_numbers=(1, 2),
            commits_ahead=0,
            dirty=False,
        ),
    )
    assert beta2_tagged.display == "v0.1.0-beta.2"
    assert beta2_tagged.pep440 == "0.1.0b2"

    beta_next_untagged = resolve_version_info(
        root=tmp_path,
        env={},
        git_info=GitMetadata(
            branch="beta",
            commit="333cccc",
            head_tags=(),
            merged_beta_numbers=(1,),
            commits_ahead=3,
            dirty=False,
        ),
    )
    assert beta_next_untagged.display == "v0.1.0-beta.2+333cccc"
    assert beta_next_untagged.pep440 == "0.1.0b2.dev3+g333cccc"


def test_main_branch_and_release_tag(tmp_path: Path) -> None:
    _setup_version_toml(tmp_path, "0.1.0")
    rel = resolve_version_info(
        root=tmp_path,
        env={},
        git_info=GitMetadata(branch="main", commit="999ffff", dirty=False),
    )
    assert rel.channel == "main"
    assert rel.display == "v0.1.0"
    assert rel.pep440 == "0.1.0"

    tag_rel = resolve_version_info(
        root=tmp_path,
        env={},
        git_info=GitMetadata(
            branch=None, commit="999ffff", head_tags=("v0.1.0",), dirty=False
        ),
    )
    assert tag_rel.channel == "main"
    assert tag_rel.display == "v0.1.0"
    assert tag_rel.pep440 == "0.1.0"


def test_pep440_strict_ordering() -> None:
    assert (
        Version("0.1.0.dev1+gd4b8e27")
        < Version("0.1.0b1")
        < Version("0.1.0b2.dev1+g333cccc")
        < Version("0.1.0b2")
        < Version("0.1.0")
    )


def test_env_override_and_baked_fallback(tmp_path: Path) -> None:
    _setup_version_toml(tmp_path, "0.1.0")
    docker_dev = resolve_version_info(
        root=tmp_path,
        env={"WARDENDB_BRANCH": "refs/heads/dev", "WARDENDB_COMMIT": "deadbeef1234"},
        git_info=None,
    )
    assert docker_dev.channel == "dev"
    assert docker_dev.display == "v0.1.0-dev+deadbee"
    assert docker_dev.pep440.startswith("0.1.0.dev")

    baked_only = resolve_version_info(
        root=tmp_path,
        env={},
        git_info=None,
        baked_info={
            "base": "0.1.0",
            "channel": "beta",
            "beta_number": 2,
            "commits_ahead": 0,
            "commit": "cafe123",
            "branch": "beta",
            "tag": "v0.1.0-beta.2",
            "dirty": False,
        },
    )
    assert baked_only.display == "v0.1.0-beta.2"
    assert baked_only.pep440 == "0.1.0b2"


def test_release_script_helpers(tmp_path: Path) -> None:
    _setup_version_toml(tmp_path, "0.1.0")
    _RELEASE.bump_version_file("0.2.0", root=tmp_path)
    assert (tmp_path / "version.toml").read_text(encoding="utf-8") == '[version]\nbase = "0.2.0"\n'
    assert _RELEASE.compute_next_beta_tag("0.1.0", []) == "v0.1.0-beta.1"
    assert (
        _RELEASE.compute_next_beta_tag("0.1.0", ["v0.1.0-beta.1", "v0.1.0-beta.2"])
        == "v0.1.0-beta.3"
    )
