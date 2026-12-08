"""Release and version management CLI helper for WardenDB."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from wardendb.version import _parse_beta_tag, read_base_version, resolve_version_info  # noqa: E402

_BASE_RE = re.compile(r"^\d+\.\d+\.\d+$")


def bump_version_file(new_base: str, root: Path = ROOT) -> Path:
    """Validate and write a new X.Y.Z base version into version.toml."""
    cleaned = new_base.strip().lstrip("v")
    if not _BASE_RE.match(cleaned):
        raise ValueError(f"Invalid semantic base version '{new_base}'. Expected X.Y.Z.")
    vfile = root / "version.toml"
    vfile.write_text(f'[version]\nbase = "{cleaned}"\n', encoding="utf-8")
    return vfile


def compute_next_beta_tag(base: str, existing_tags: list[str]) -> str:
    """Compute the next vX.Y.Z-beta.N tag given existing Git tags."""
    nums = [n for tag in existing_tags if (n := _parse_beta_tag(tag, base)) is not None]
    next_num = (max(nums) + 1) if nums else 1
    return f"v{base}-beta.{next_num}"


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(root),
        capture_output=True,
        text=True,
        check=check,
    )


def _ensure_clean_and_branch(root: Path, expected_branch: str, allow_dirty: bool) -> None:
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if branch != expected_branch:
        raise RuntimeError(
            f"Expected git branch '{expected_branch}', currently on '{branch}'."
        )
    if not allow_dirty:
        status = _git(root, "status", "--porcelain").stdout.strip()
        if status:
            raise RuntimeError(
                "Working tree has uncommitted changes (pass --allow-dirty to override)."
            )


def main(argv: list[str] | None = None) -> int:
    """Entrypoint for `scripts/release.py`."""
    parser = argparse.ArgumentParser(
        prog="release.py",
        description="WardenDB version & Git tag release helper.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_show = sub.add_parser("show", help="Print resolved version metadata")
    p_show.add_argument("--json", action="store_true", help="Output JSON")

    p_bump = sub.add_parser("bump", help="Set base version in version.toml")
    p_bump.add_argument("version", help="New base version (X.Y.Z)")

    p_beta = sub.add_parser("tag-beta", help="Create next vX.Y.Z-beta.N tag on beta branch")
    p_beta.add_argument("--push", action="store_true", help="Push tag to origin")
    p_beta.add_argument("--dry-run", action="store_true", help="Print tag without creating it")
    p_beta.add_argument("--allow-dirty", action="store_true", help="Allow dirty working tree")

    p_rel = sub.add_parser("tag-release", help="Create vX.Y.Z release tag on main branch")
    p_rel.add_argument("--push", action="store_true", help="Push tag to origin")
    p_rel.add_argument("--dry-run", action="store_true", help="Print tag without creating it")
    p_rel.add_argument("--allow-dirty", action="store_true", help="Allow dirty working tree")

    args = parser.parse_args(argv)

    if args.cmd == "show":
        info = resolve_version_info(root=ROOT)
        if args.json:
            print(json.dumps(info.to_dict(), indent=2))
        else:
            print(f"display: {info.display}")
            print(f"pep440:  {info.pep440}")
            print(f"channel: {info.channel}")
            print(f"branch:  {info.branch or 'unknown'}")
            print(f"commit:  {info.commit or 'unknown'}")
            print(f"dirty:   {info.dirty}")
        return 0

    if args.cmd == "bump":
        try:
            vfile = bump_version_file(args.version, ROOT)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(f"Updated {vfile} to base version {read_base_version(ROOT)}")
        return 0

    base = read_base_version(ROOT)

    if args.cmd == "tag-beta":
        all_tags = _git(ROOT, "tag", "--list", f"v{base}-beta.*").stdout.splitlines()
        tag = compute_next_beta_tag(base, all_tags)
        if args.dry_run:
            print(f"[dry-run] Would create tag: {tag}")
            return 0
        try:
            _ensure_clean_and_branch(ROOT, "beta", args.allow_dirty)
        except RuntimeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        _git(ROOT, "tag", "-a", tag, "-m", f"Release {tag}")
        print(f"Created tag {tag}")
        if args.push:
            _git(ROOT, "push", "origin", tag)
            print(f"Pushed tag {tag} to origin")
        return 0

    if args.cmd == "tag-release":
        tag = f"v{base}"
        if args.dry_run:
            print(f"[dry-run] Would create tag: {tag}")
            return 0
        try:
            _ensure_clean_and_branch(ROOT, "main", args.allow_dirty)
        except RuntimeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        _git(ROOT, "tag", "-a", tag, "-m", f"Release {tag}")
        print(f"Created tag {tag}")
        if args.push:
            _git(ROOT, "push", "origin", tag)
            print(f"Pushed tag {tag} to origin")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
