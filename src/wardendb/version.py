"""Branch-aware version resolution for WardenDB (pure Python stdlib)."""

from __future__ import annotations

import os
import re
import subprocess
import tomllib
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

Channel = Literal["main", "beta", "dev"]

_SEMVER_BASE_RE = re.compile(r"^\d+\.\d+\.\d+$")


class GitMetadata:
    """Snapshot of Git branch, commit, tags, and dirty state."""

    def __init__(
        self,
        branch: str | None = None,
        commit: str | None = None,
        head_tags: tuple[str, ...] = (),
        merged_beta_numbers: tuple[int, ...] = (),
        commits_ahead: int = 0,
        dirty: bool = False,
    ) -> None:
        self.branch = branch
        self.commit = commit
        self.head_tags = head_tags
        self.merged_beta_numbers = merged_beta_numbers
        self.commits_ahead = commits_ahead
        self.dirty = dirty

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, GitMetadata):
            return NotImplemented
        return (
            self.branch,
            self.commit,
            self.head_tags,
            self.merged_beta_numbers,
            self.commits_ahead,
            self.dirty,
        ) == (
            other.branch,
            other.commit,
            other.head_tags,
            other.merged_beta_numbers,
            other.commits_ahead,
            other.dirty,
        )

    def __repr__(self) -> str:
        return (
            f"GitMetadata(branch={self.branch!r}, commit={self.commit!r}, "
            f"head_tags={self.head_tags!r}, merged_beta_numbers={self.merged_beta_numbers!r}, "
            f"commits_ahead={self.commits_ahead!r}, dirty={self.dirty!r})"
        )


class VersionInfo:
    """Resolved dual SemVer-display and PEP 440 version details."""

    def __init__(
        self,
        base: str,
        channel: Channel,
        beta_number: int | None = None,
        commits_ahead: int = 0,
        commit: str | None = None,
        branch: str | None = None,
        tag: str | None = None,
        dirty: bool = False,
    ) -> None:
        self.base = base
        self.channel = channel
        self.beta_number = beta_number
        self.commits_ahead = commits_ahead
        self.commit = commit
        self.branch = branch
        self.tag = tag
        self.dirty = dirty

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, VersionInfo):
            return NotImplemented
        return self.to_dict() == other.to_dict()

    def __repr__(self) -> str:
        return (
            f"VersionInfo(base={self.base!r}, channel={self.channel!r}, "
            f"beta_number={self.beta_number!r}, commits_ahead={self.commits_ahead!r}, "
            f"commit={self.commit!r}, branch={self.branch!r}, tag={self.tag!r}, "
            f"dirty={self.dirty!r})"
        )

    @property
    def display(self) -> str:
        """Human-friendly SemVer/tag-style version string."""
        suffix = "-dirty" if self.dirty else ""
        if self.channel == "main":
            return f"v{self.base}{suffix}"
        if self.channel == "beta":
            num = self.beta_number or 1
            if self.tag and not self.dirty and self.commits_ahead == 0:
                return f"v{self.base}-beta.{num}"
            local = f"+{self.commit}" if self.commit else ""
            return f"v{self.base}-beta.{num}{local}{suffix}"
        local = f"+{self.commit}" if self.commit else ""
        return f"v{self.base}-dev{local}{suffix}"

    @property
    def pep440_clean(self) -> str:
        """PEP 440 version without dirty suffix (safe for packaging and lockfiles)."""
        local = f"+g{self.commit}" if self.commit else ""
        if self.channel == "main":
            return self.base
        if self.channel == "beta":
            num = self.beta_number or 1
            if self.tag and self.commits_ahead == 0:
                return f"{self.base}b{num}"
            return f"{self.base}b{num}.dev{self.commits_ahead}{local}"
        return f"{self.base}.dev{self.commits_ahead}{local}"

    @property
    def pep440(self) -> str:
        """PEP 440 version reflecting dirty local state when applicable."""
        clean = self.pep440_clean
        if not self.dirty:
            return clean
        return f"{clean}.dirty" if "+" in clean else f"{clean}+dirty"

    def to_dict(self) -> dict[str, Any]:
        """Serialize version metadata for CLI JSON, REST APIs, and About UI."""
        return {
            "base": self.base,
            "channel": self.channel,
            "beta_number": self.beta_number,
            "commits_ahead": self.commits_ahead,
            "commit": self.commit,
            "branch": self.branch,
            "tag": self.tag,
            "dirty": self.dirty,
            "display": self.display,
            "pep440": self.pep440,
            "pep440_clean": self.pep440_clean,
        }


def find_repo_root(start: Path | None = None) -> Path | None:
    """Walk upward from start (or this file) to find the directory containing version.toml."""
    origin = (start or Path(__file__).resolve()).resolve()
    candidates = [origin, *origin.parents]
    for candidate in candidates:
        if (candidate / "version.toml").is_file():
            return candidate
    return None


def _load_baked_info() -> dict[str, Any] | None:
    try:
        from wardendb import _build_info  # type: ignore[attr-defined]

        data = getattr(_build_info, "BUILD_INFO", None)
        return dict(data) if isinstance(data, dict) else None
    except ImportError:
        return None


def read_base_version(
    root: Path | None = None,
    baked_info: Mapping[str, Any] | None = None,
) -> str:
    """Read base X.Y.Z version from version.toml, falling back to baked build info."""
    repo_root = root if root is not None else find_repo_root()
    if repo_root is not None:
        vfile = repo_root / "version.toml"
        if vfile.is_file():
            try:
                parsed = tomllib.loads(vfile.read_text(encoding="utf-8"))
                base = parsed.get("version", {}).get("base")
                if isinstance(base, str) and _SEMVER_BASE_RE.match(base.strip()):
                    return base.strip()
            except (OSError, tomllib.TOMLDecodeError):
                pass

    baked = baked_info if baked_info is not None else _load_baked_info()
    if baked and isinstance(baked.get("base"), str):
        candidate = baked["base"].strip()
        if _SEMVER_BASE_RE.match(candidate):
            return candidate

    return "0.1.0"


def _run_git(root: Path, *args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def _parse_beta_tag(tag: str, base: str) -> int | None:
    pattern = re.compile(rf"^v?{re.escape(base)}-beta\.(\d+)$")
    match = pattern.match(tag.strip())
    return int(match.group(1)) if match else None


def _is_release_tag(tag: str, base: str) -> bool:
    return tag.strip() in (f"v{base}", base)


def inspect_git(root: Path, base: str) -> GitMetadata | None:
    """Collect current branch, commit, tags, and dirty status from git."""
    if not (root / ".git").exists():
        return None

    commit = _run_git(root, "rev-parse", "--short=7", "HEAD")
    if commit is None:
        return None

    branch = _run_git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        branch = None

    raw_head_tags = _run_git(root, "tag", "--points-at", "HEAD") or ""
    head_tags = tuple(t.strip() for t in raw_head_tags.splitlines() if t.strip())

    raw_merged_betas = (
        _run_git(root, "tag", "--list", f"v{base}-beta.*", "--merged", "HEAD") or ""
    )
    merged_nums: list[int] = []
    for line in raw_merged_betas.splitlines():
        num = _parse_beta_tag(line, base)
        if num is not None:
            merged_nums.append(num)

    status_out = _run_git(root, "status", "--porcelain")
    dirty = bool(status_out)

    commits_ahead = 0
    if merged_nums and branch == "beta":
        max_beta = max(merged_nums)
        cnt_str = _run_git(root, "rev-list", "--count", f"v{base}-beta.{max_beta}..HEAD")
        commits_ahead = int(cnt_str) if cnt_str and cnt_str.isdigit() else 0
    else:
        cnt_str = _run_git(root, "rev-list", "--count", "HEAD")
        commits_ahead = int(cnt_str) if cnt_str and cnt_str.isdigit() else 0

    return GitMetadata(
        branch=branch,
        commit=commit[:7] if commit else None,
        head_tags=head_tags,
        merged_beta_numbers=tuple(sorted(set(merged_nums))),
        commits_ahead=commits_ahead,
        dirty=dirty,
    )


def _clean_ref_name(raw: str | None) -> str | None:
    if not raw:
        return None
    val = raw.strip()
    for prefix in ("refs/heads/", "refs/tags/", "origin/"):
        if val.startswith(prefix):
            val = val[len(prefix) :]
    return val or None


def resolve_version_info(
    root: Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
    git_info: GitMetadata | None = None,
    baked_info: Mapping[str, Any] | None = None,
) -> VersionInfo:
    """Resolve complete VersionInfo from env overrides, git metadata, or baked build info."""
    env_map = os.environ if env is None else env
    repo_root = root if root is not None else find_repo_root()
    baked = baked_info if baked_info is not None else _load_baked_info()

    base = env_map.get("WARDENDB_VERSION_BASE", "").strip()
    if not _SEMVER_BASE_RE.match(base):
        base = read_base_version(repo_root, baked)

    env_branch = _clean_ref_name(env_map.get("WARDENDB_BRANCH") or env_map.get("GIT_BRANCH"))
    env_commit = (env_map.get("WARDENDB_COMMIT") or env_map.get("GIT_COMMIT") or "").strip()[:7]
    env_tag = _clean_ref_name(env_map.get("WARDENDB_TAG") or env_map.get("GIT_TAG"))
    env_dirty_raw = env_map.get("WARDENDB_DIRTY", "").strip().lower()
    has_env_override = bool(env_branch or env_commit or env_tag)

    if has_env_override:
        dirty = env_dirty_raw in ("1", "true", "yes")
        return _resolve_from_fields(
            base=base,
            branch=env_branch,
            commit=env_commit or None,
            head_tags=(env_tag,) if env_tag else (),
            merged_beta_numbers=(),
            commits_ahead=0 if env_tag else 1,
            dirty=dirty,
        )

    resolved_git = git_info
    if resolved_git is None and repo_root is not None:
        resolved_git = inspect_git(repo_root, base)

    if resolved_git is not None:
        return _resolve_from_fields(
            base=base,
            branch=resolved_git.branch,
            commit=resolved_git.commit,
            head_tags=resolved_git.head_tags,
            merged_beta_numbers=resolved_git.merged_beta_numbers,
            commits_ahead=resolved_git.commits_ahead,
            dirty=resolved_git.dirty,
        )

    if baked:
        channel_raw = str(baked.get("channel") or "dev")
        channel: Channel = (
            channel_raw if channel_raw in ("main", "beta", "dev") else "dev"  # type: ignore[assignment]
        )
        beta_num = baked.get("beta_number")
        return VersionInfo(
            base=base,
            channel=channel,
            beta_number=int(beta_num) if isinstance(beta_num, int) else None,
            commits_ahead=int(baked.get("commits_ahead") or 0),
            commit=str(baked["commit"])[:7] if baked.get("commit") else None,
            branch=str(baked["branch"]) if baked.get("branch") else None,
            tag=str(baked["tag"]) if baked.get("tag") else None,
            dirty=bool(baked.get("dirty", False)),
        )

    return VersionInfo(base=base, channel="dev", commit=None, branch=None)


def _resolve_from_fields(
    *,
    base: str,
    branch: str | None,
    commit: str | None,
    head_tags: tuple[str, ...],
    merged_beta_numbers: tuple[int, ...],
    commits_ahead: int,
    dirty: bool,
) -> VersionInfo:
    for tag in head_tags:
        if _is_release_tag(tag, base):
            return VersionInfo(
                base=base,
                channel="main",
                commit=commit,
                branch=branch or "main",
                tag=tag,
                dirty=dirty,
            )

    head_betas = [(t, n) for t in head_tags if (n := _parse_beta_tag(t, base)) is not None]
    if head_betas:
        exact_tag, exact_num = max(head_betas, key=lambda item: item[1])
        return VersionInfo(
            base=base,
            channel="beta",
            beta_number=exact_num,
            commits_ahead=0,
            commit=commit,
            branch=branch or "beta",
            tag=exact_tag,
            dirty=dirty,
        )

    if branch == "main":
        return VersionInfo(
            base=base,
            channel="main",
            commit=commit,
            branch="main",
            dirty=dirty,
        )

    if branch == "beta":
        next_beta = (max(merged_beta_numbers) + 1) if merged_beta_numbers else 1
        return VersionInfo(
            base=base,
            channel="beta",
            beta_number=next_beta,
            commits_ahead=max(1, commits_ahead) if commits_ahead == 0 else commits_ahead,
            commit=commit,
            branch="beta",
            dirty=dirty,
        )

    return VersionInfo(
        base=base,
        channel="dev",
        commits_ahead=commits_ahead,
        commit=commit,
        branch=branch,
        dirty=dirty,
    )


@lru_cache(maxsize=1)
def _cached_version_info() -> VersionInfo:
    return resolve_version_info()


def get_version_info(refresh: bool = False) -> VersionInfo:
    """Return resolved VersionInfo (cached unless refresh=True)."""
    if refresh:
        _cached_version_info.cache_clear()
    return _cached_version_info()


def get_build_version() -> str:
    """Return PEP 440 version string for Hatchling dynamic package versioning."""
    return resolve_version_info().pep440_clean
