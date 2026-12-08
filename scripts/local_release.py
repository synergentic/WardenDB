"""Local cross-platform signed release orchestrator for WardenDB.

Coordinates Windows (local build + Fenrir hardware-token Authenticode signing),
macOS (Griffin Studio + synergentic-macos-sign + Apple notarization),
Linux (Fenrir Ubuntu 24.04 Docker container), Python wheel/sdist, and GitHub Release
publishing to synergentic/WardenDB.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALL_PLATFORMS: tuple[str, ...] = ("windows", "macos", "linux", "python")
DEFAULT_REPO = "synergentic/WardenDB"
DEFAULT_GRIFFIN_HOST = "ai_juan_griffin"
DEFAULT_FENRIR_HOST = "ai_root_fenrir"
GRIFFIN_BUILD_DIR = "$HOME/synergentic/builds/WardenDB"
FENRIR_LINUX_BUILD_DIR = "/var/tmp/wardendb-linux-build"


def parse_platforms(raw: str) -> list[str]:
    """Parse, validate, and deduplicate a comma-separated platform list."""
    parts = [part.strip().lower() for part in raw.split(",") if part.strip()]
    if not parts:
        raise ValueError(
            f"Platform list cannot be empty. Choose from: {', '.join(ALL_PLATFORMS)}."
        )
    seen: list[str] = []
    for name in parts:
        if name not in ALL_PLATFORMS:
            raise ValueError(
                f"Unknown platform '{name}'. Valid platforms: {', '.join(ALL_PLATFORMS)}."
            )
        if name not in seen:
            seen.append(name)
    return seen


def is_prerelease_tag(tag: str) -> bool:
    """Return True for rolling dev-latest or alpha/beta/rc/dev prerelease tags."""
    lowered = tag.strip().lower()
    if lowered == "dev-latest":
        return True
    return any(marker in lowered for marker in ("-dev", "-beta", "-alpha", "-rc"))


def compute_version_env(tag: str | None, branch: str, short_sha: str) -> dict[str, str]:
    """Compute WARDENDB_* version environment variables for deterministic builds."""
    env = {"WARDENDB_COMMIT": short_sha[:7]}
    cleaned_tag = (tag or "").strip()
    if cleaned_tag.startswith("v"):
        env["WARDENDB_TAG"] = cleaned_tag
    else:
        env["WARDENDB_BRANCH"] = branch.strip() or "dev"
    return env


def parse_fenrir_codesign_status(raw_json: str) -> tuple[bool, str]:
    """Validate `holaryn_codesign.py status` JSON for hardware token readiness."""
    try:
        payload = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        return False, f"Invalid JSON from holaryn_codesign status: {exc}"

    service = payload.get("service")
    if not isinstance(service, dict):
        return False, "Missing 'service' section in holaryn_codesign status output."

    token_present = service.get("token_present") is True
    latched = service.get("latched") is True
    cert_expired = service.get("certificate_expired") is True
    problems = service.get("problems") or []

    if not token_present:
        return False, "Hardware code-signing token is not present on Fenrir."
    if latched:
        latch_reason = service.get("latch") or "PIN failure latch active"
        return False, f"Fenrir code-signing service is latched: {latch_reason}."
    if cert_expired:
        return False, "Windows code-signing certificate on Fenrir is expired."
    if problems:
        return False, f"Fenrir code-signing service reported problems: {problems}."

    serial = service.get("token_serial") or "unknown"
    days = service.get("certificate_days_remaining")
    days_note = f", {days}d cert remaining" if days is not None else ""
    return True, f"token serial {serial} ready{days_note}"


def write_sha256sums(staging_dir: Path) -> Path:
    """Write SHA256SUMS.txt for all asset files in staging_dir, sorted by filename."""
    files = sorted(
        (p for p in staging_dir.iterdir() if p.is_file() and p.name != "SHA256SUMS.txt"),
        key=lambda p: p.name,
    )
    lines: list[str] = []
    for file_path in files:
        digest = hashlib.sha256()
        with file_path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        lines.append(f"{digest.hexdigest()}  {file_path.name}")
    out_path = staging_dir / "SHA256SUMS.txt"
    content = ("\n".join(lines) + "\n") if lines else ""
    out_path.write_text(content, encoding="utf-8", newline="\n")
    return out_path


def _run(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    capture: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=merged_env,
        capture_output=capture,
        text=True,
        check=check,
    )


def _ssh_cmd(host: str, remote_script: str) -> list[str]:
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, remote_script]


def _scp_from(host: str, remote_path: str, local_dir: Path) -> Path:
    filename = Path(remote_path).name
    dest = local_dir / filename
    _run(
        ["scp", "-o", "BatchMode=yes", f"{host}:{remote_path}", str(dest)],
        cwd=ROOT,
    )
    return dest


def _find_makensis() -> str | None:
    found = shutil.which("makensis.exe") or shutil.which("makensis")
    if found:
        return found
    for candidate in (
        Path(r"C:\Program Files (x86)\NSIS\makensis.exe"),
        Path(r"C:\Program Files\NSIS\makensis.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "NSIS" / "makensis.exe",
    ):
        if str(candidate) and candidate.is_file():
            return str(candidate)
    return None


def _resolve_git_target(ref: str | None) -> tuple[str, str, str]:
    target = ref or "HEAD"
    full_sha = _run(
        ["git", "rev-parse", "--verify", f"{target}^{{commit}}"],
        cwd=ROOT,
        capture=True,
    ).stdout.strip()
    branch = _run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=ROOT,
        capture=True,
    ).stdout.strip()
    if branch == "HEAD":
        branch = "main"
    return full_sha, full_sha[:7], branch


def _is_commit_on_origin(full_sha: str) -> bool:
    proc = _run(
        ["git", "branch", "-r", "--contains", full_sha],
        cwd=ROOT,
        capture=True,
        check=False,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        return True
    tags_proc = _run(
        ["git", "ls-remote", "--tags", "origin"],
        cwd=ROOT,
        capture=True,
        check=False,
    )
    if tags_proc.returncode == 0 and full_sha in tags_proc.stdout:
        return True
    return False


def run_preflight(
    *,
    platforms: list[str],
    griffin_host: str,
    fenrir_host: str,
    sign: bool,
    publish_requested: bool,
    allow_dirty: bool,
    preflight_only: bool,
    full_sha: str,
) -> None:
    """Validate local tools, git state, remote SSH hosts, and signing readiness."""
    print("=== WardenDB Release Preflight ===")

    dirty_out = _run(["git", "status", "--porcelain"], cwd=ROOT, capture=True).stdout.strip()
    if dirty_out and not allow_dirty:
        raise RuntimeError(
            "Working tree has uncommitted changes (commit/stash or pass --allow-dirty)."
        )
    if dirty_out:
        print("[WARN] Working tree is dirty (--allow-dirty set).")
    else:
        print(f"[OK]   Git working tree clean ({full_sha[:7]})")

    if "macos" in platforms or "linux" in platforms:
        if _is_commit_on_origin(full_sha):
            print(f"[OK]   Target commit {full_sha[:7]} is pushed to origin")
        elif preflight_only and allow_dirty:
            print(
                f"[WARN] Target commit {full_sha[:7]} is not on origin yet "
                "(push before running remote macOS/Linux builds)"
            )
        else:
            raise RuntimeError(
                f"Target commit {full_sha[:7]} is not pushed to origin; "
                "push commit/tag so griffin and fenrir can fetch it."
            )

    if "windows" in platforms:
        makensis = _find_makensis()
        if not makensis:
            raise RuntimeError("makensis.exe (NSIS) not found locally.")
        print(f"[OK]   NSIS makensis found: {makensis}")
        if sign:
            proc = _run(
                _ssh_cmd(
                    fenrir_host,
                    "python3 /opt/holaryn-codesign/holaryn_codesign.py status",
                ),
                capture=True,
            )
            ok, detail = parse_fenrir_codesign_status(proc.stdout)
            if not ok:
                raise RuntimeError(f"Fenrir signing preflight failed: {detail}")
            print(f"[OK]   Fenrir Windows token ({fenrir_host}): {detail}")

    if "macos" in platforms:
        tool_check = _run(
            _ssh_cmd(
                griffin_host,
                'export PATH="/opt/homebrew/bin:$HOME/.local/bin:$PATH"; which uv git',
            ),
            capture=True,
        )
        uv_path = tool_check.stdout.strip().splitlines()[0]
        print(f"[OK]   Griffin macOS tools ({griffin_host}): {uv_path}")
        if sign:
            sign_check = _run(
                _ssh_cmd(
                    griffin_host,
                    'export PATH="/opt/homebrew/bin:$HOME/.local/bin:$PATH"; '
                    "synergentic-macos-sign preflight",
                ),
                capture=True,
            )
            print(f"[OK]   Griffin macOS signing: {sign_check.stdout.strip()}")

    if "linux" in platforms:
        docker_ver = _run(
            _ssh_cmd(fenrir_host, "docker info --format '{{.ServerVersion}}'"),
            capture=True,
        ).stdout.strip()
        print(f"[OK]   Fenrir Docker ({fenrir_host}): v{docker_ver}")

    if "python" in platforms:
        uv_local = shutil.which("uv")
        if not uv_local:
            raise RuntimeError("uv was not found on PATH locally.")
        print(f"[OK]   Local uv: {uv_local}")

    if publish_requested or preflight_only:
        gh_path = shutil.which("gh")
        if not gh_path:
            raise RuntimeError("GitHub CLI (gh) was not found on PATH locally.")
        _run(["gh", "auth", "status"], capture=True)
        print("[OK]   GitHub CLI authenticated")


def build_windows(
    *,
    staging_dir: Path,
    version_env: dict[str, str],
    sign: bool,
    fenrir_host: str,
    reason: str,
) -> list[Path]:
    """Build (and optionally Fenrir-sign) Windows binaries and NSIS installer locally."""
    print("\n=== [Windows] Building local Windows artifacts ===")
    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(ROOT / "build-win.ps1"),
        "-Clean",
    ]
    if sign:
        cmd.extend(["-SignViaFenrir", "-FenrirHost", fenrir_host, "-SignReason", reason])
    _run(cmd, cwd=ROOT, env=version_env)

    dist_dir = ROOT / "dist"
    candidates = sorted(dist_dir.glob("WardenDB-Setup-*.exe")) + sorted(
        dist_dir.glob("WardenDB-*-win-x64.zip")
    )
    if len(candidates) < 2:
        raise RuntimeError(f"Expected Windows installer and zip in {dist_dir}, found: {candidates}")

    copied: list[Path] = []
    for src in candidates:
        dest = staging_dir / src.name
        shutil.copy2(src, dest)
        copied.append(dest)
    return copied


def build_macos(
    *,
    staging_dir: Path,
    repo: str,
    full_sha: str,
    version_env: dict[str, str],
    griffin_host: str,
    sign: bool,
    notarize: bool,
    reason: str,
) -> list[Path]:
    """Build (and optionally sign + notarize) macOS app, DMG, and ZIP on Griffin."""
    print(f"\n=== [macOS] Building on {griffin_host} ===")
    repo_url = f"https://github.com/{repo}.git"
    env_exports = [
        f"export {k}={shlex.quote(v)}" for k, v in sorted(version_env.items())
    ]
    env_exports.append(f"export WARDENDB_MAC_SIGN={'1' if sign else '0'}")
    env_exports.append(f"export WARDENDB_MAC_NOTARIZE={'1' if notarize else '0'}")
    env_exports.append(f"export WARDENDB_SIGN_REASON={shlex.quote(reason)}")

    remote_script = "\n".join(
        [
            "set -euo pipefail",
            'export PATH="/opt/homebrew/bin:$HOME/.local/bin:$PATH"',
            *env_exports,
            f'BUILD_DIR="{GRIFFIN_BUILD_DIR}"',
            'mkdir -p "$(dirname "${BUILD_DIR}")"',
            'if [ ! -d "${BUILD_DIR}/.git" ]; then',
            f'  git clone {shlex.quote(repo_url)} "${{BUILD_DIR}}"',
            "fi",
            'cd "${BUILD_DIR}"',
            "git fetch --tags --prune origin",
            f"git checkout --force {shlex.quote(full_sha)}",
            "git clean -fdx",
            "bash packaging/macos/build-mac.sh",
        ]
    )
    _run(_ssh_cmd(griffin_host, remote_script), cwd=ROOT)

    list_script = (
        f'for f in "{GRIFFIN_BUILD_DIR}"/dist/WardenDB-*-macos-*.dmg '
        f'"{GRIFFIN_BUILD_DIR}"/dist/WardenDB-*-macos-*.zip; do '
        '[ -e "$f" ] && printf "%s\\n" "$f"; done'
    )
    listed = _run(_ssh_cmd(griffin_host, list_script), capture=True).stdout.splitlines()
    remote_paths = [line.strip() for line in listed if line.strip()]
    if len(remote_paths) < 2:
        raise RuntimeError(f"Expected macOS DMG and ZIP on {griffin_host}, found: {remote_paths}")

    return [_scp_from(griffin_host, rpath, staging_dir) for rpath in remote_paths]


def build_linux(
    *,
    staging_dir: Path,
    repo: str,
    full_sha: str,
    version_env: dict[str, str],
    fenrir_host: str,
) -> list[Path]:
    """Build portable Linux tarball in Ubuntu 24.04 Docker container on Fenrir."""
    print(f"\n=== [Linux] Building Ubuntu 24.04 tarball on {fenrir_host} ===")
    repo_url = f"https://github.com/{repo}.git"
    env_exports = [
        f"export {k}={shlex.quote(v)}" for k, v in sorted(version_env.items())
    ]

    remote_script = "\n".join(
        [
            "set -euo pipefail",
            *env_exports,
            f"BUILD_DIR={shlex.quote(FENRIR_LINUX_BUILD_DIR)}",
            'if [ ! -d "${BUILD_DIR}/.git" ]; then',
            f'  git clone {shlex.quote(repo_url)} "${{BUILD_DIR}}"',
            "fi",
            'cd "${BUILD_DIR}"',
            "git fetch --tags --prune origin",
            f"git checkout --force {shlex.quote(full_sha)}",
            "git clean -fdx",
            "bash packaging/linux/build-linux-docker.sh",
        ]
    )
    _run(_ssh_cmd(fenrir_host, remote_script), cwd=ROOT)

    list_script = (
        f'for f in {shlex.quote(FENRIR_LINUX_BUILD_DIR)}/dist/WardenDB-*-linux-*.tar.gz; do '
        '[ -e "$f" ] && printf "%s\\n" "$f"; done'
    )
    listed = _run(_ssh_cmd(fenrir_host, list_script), capture=True).stdout.splitlines()
    remote_paths = [line.strip() for line in listed if line.strip()]
    if not remote_paths:
        raise RuntimeError(f"Expected Linux tarball on {fenrir_host}, found none.")

    return [_scp_from(fenrir_host, rpath, staging_dir) for rpath in remote_paths]


def build_python(*, staging_dir: Path, version_env: dict[str, str]) -> list[Path]:
    """Build pure-Python wheel and source tarball locally."""
    print("\n=== [Python] Building wheel and sdist ===")
    tmp_out = staging_dir / "_python_tmp"
    if tmp_out.exists():
        shutil.rmtree(tmp_out)
    tmp_out.mkdir(parents=True, exist_ok=True)
    try:
        _run(["uv", "build", "--out-dir", str(tmp_out)], cwd=ROOT, env=version_env)
        copied: list[Path] = []
        for src in sorted(tmp_out.glob("*")):
            if src.suffix in (".whl", ".gz") and src.is_file():
                dest = staging_dir / src.name
                shutil.copy2(src, dest)
                copied.append(dest)
        if len(copied) < 2:
            raise RuntimeError(f"Expected .whl and .tar.gz in {tmp_out}, found: {copied}")
        return copied
    finally:
        if tmp_out.exists():
            shutil.rmtree(tmp_out, ignore_errors=True)


def publish_github_release(
    *,
    repo: str,
    tag: str,
    full_sha: str,
    staging_dir: Path,
    draft: bool,
    prerelease: bool,
    signed: bool,
) -> None:
    """Publish staged assets and SHA256SUMS.txt to a GitHub Release via `gh`."""
    print(f"\n=== [GitHub] Publishing release {tag} to {repo} ===")
    write_sha256sums(staging_dir)
    assets = sorted((p for p in staging_dir.iterdir() if p.is_file()), key=lambda p: p.name)
    if not assets:
        raise RuntimeError(f"No release assets found in {staging_dir}.")

    if tag == "dev-latest":
        _run(
            ["gh", "release", "delete", tag, "-R", repo, "--cleanup-tag", "-y"],
            cwd=ROOT,
            check=False,
        )

    short_sha = full_sha[:7]
    sig_note = "Signed and notarized builds" if signed else "Unsigned local test builds"
    title = f"WardenDB {tag}"
    notes = f"{sig_note} from commit `{short_sha}` via `scripts/local_release.py`."

    cmd = [
        "gh",
        "release",
        "create",
        tag,
        *[str(p) for p in assets],
        "-R",
        repo,
        "--target",
        full_sha,
        "--title",
        title,
        "--notes",
        notes,
    ]
    if draft:
        cmd.append("--draft")
    if prerelease or is_prerelease_tag(tag):
        cmd.append("--prerelease")

    _run(cmd, cwd=ROOT)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="local_release.py",
        description="Orchestrate local cross-platform signed WardenDB builds and GitHub releases.",
    )
    parser.add_argument(
        "--tag",
        help=(
            "Release tag (required unless --preflight-only, e.g. v0.1.0, "
            "v0.1.0-beta.1, dev-latest)."
        ),
    )
    parser.add_argument(
        "--ref",
        help="Git commit/branch/tag to build across all hosts (defaults to local HEAD).",
    )
    parser.add_argument(
        "--repo",
        default=DEFAULT_REPO,
        help=f"GitHub repo (default: {DEFAULT_REPO}).",
    )
    parser.add_argument(
        "--griffin-host",
        default=DEFAULT_GRIFFIN_HOST,
        help=f"SSH host alias for macOS builds/signing (default: {DEFAULT_GRIFFIN_HOST}).",
    )
    parser.add_argument(
        "--fenrir-host",
        default=DEFAULT_FENRIR_HOST,
        help=(
            "SSH host alias for Linux Docker & Windows token signing "
            f"(default: {DEFAULT_FENRIR_HOST})."
        ),
    )
    parser.add_argument(
        "--platforms",
        default=",".join(ALL_PLATFORMS),
        help="Comma-separated platforms from windows,macos,linux,python (default: all).",
    )
    parser.add_argument("--no-sign", action="store_true", help="Skip Windows and macOS signing.")
    parser.add_argument(
        "--no-notarize",
        action="store_true",
        help="Sign macOS bundle/DMG without submitting to Apple notarytool.",
    )
    parser.add_argument("--reason", help="Audit reason recorded in Synergentic signing logs.")
    parser.add_argument(
        "--output-dir",
        help="Local staging directory (default: dist/release/<tag>).",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Publish staged assets to GitHub Releases via `gh release create`.",
    )
    parser.add_argument(
        "--draft",
        action="store_true",
        help="Publish as a GitHub Draft Release (implies --publish).",
    )
    parser.add_argument(
        "--prerelease",
        action="store_true",
        help="Mark GitHub Release as prerelease (auto-enabled for dev/beta/alpha/rc tags).",
    )
    parser.add_argument(
        "--allow-dirty",
        action="store_true",
        help="Allow running with uncommitted local changes.",
    )
    parser.add_argument(
        "--preflight-only",
        action="store_true",
        help=(
            "Verify local tools, SSH hosts, Docker, and signing tokens without "
            "building or signing."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `scripts/local_release.py`."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if not args.preflight_only and not args.tag:
        parser.error("--tag is required unless --preflight-only is passed.")

    try:
        platforms = parse_platforms(args.platforms)
        full_sha, short_sha, branch = _resolve_git_target(args.ref)
        sign = not args.no_sign
        notarize = sign and (not args.no_notarize)
        publish_requested = bool(args.publish or args.draft)

        run_preflight(
            platforms=platforms,
            griffin_host=args.griffin_host,
            fenrir_host=args.fenrir_host,
            sign=sign,
            publish_requested=publish_requested,
            allow_dirty=args.allow_dirty,
            preflight_only=args.preflight_only,
            full_sha=full_sha,
        )
    except (ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.preflight_only:
        print("\nPreflight passed. Ready for local signed release.")
        return 0

    tag = args.tag.strip()
    staging_dir = Path(args.output_dir) if args.output_dir else (ROOT / "dist" / "release" / tag)
    staging_dir.mkdir(parents=True, exist_ok=True)
    version_env = compute_version_env(tag, branch, short_sha)
    reason = args.reason or f"WardenDB {tag} signed release ({short_sha})"

    try:
        built_assets: list[Path] = []
        if "windows" in platforms:
            built_assets.extend(
                build_windows(
                    staging_dir=staging_dir,
                    version_env=version_env,
                    sign=sign,
                    fenrir_host=args.fenrir_host,
                    reason=reason,
                )
            )
        if "macos" in platforms:
            built_assets.extend(
                build_macos(
                    staging_dir=staging_dir,
                    repo=args.repo,
                    full_sha=full_sha,
                    version_env=version_env,
                    griffin_host=args.griffin_host,
                    sign=sign,
                    notarize=notarize,
                    reason=reason,
                )
            )
        if "linux" in platforms:
            built_assets.extend(
                build_linux(
                    staging_dir=staging_dir,
                    repo=args.repo,
                    full_sha=full_sha,
                    version_env=version_env,
                    fenrir_host=args.fenrir_host,
                )
            )
        if "python" in platforms:
            built_assets.extend(
                build_python(staging_dir=staging_dir, version_env=version_env)
            )

        sums_path = write_sha256sums(staging_dir)
        print(f"\n=== Staged assets in {staging_dir} ===")
        for asset in [*built_assets, sums_path]:
            print(f"  - {asset.name}")

        if publish_requested:
            publish_github_release(
                repo=args.repo,
                tag=tag,
                full_sha=full_sha,
                staging_dir=staging_dir,
                draft=args.draft,
                prerelease=args.prerelease,
                signed=sign,
            )
            print(f"\nRelease published: https://github.com/{args.repo}/releases/tag/{tag}")
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
