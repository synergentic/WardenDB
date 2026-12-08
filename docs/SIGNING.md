# Code Signing, Notarization & Hybrid Release Guide

WardenDB uses a **Hybrid release model**:
- **GitHub Actions (`.github/workflows/ci-release.yml`)** — free on public repos; runs tests/linting on every push/PR and publishes rolling **unsigned** `dev-latest` previews from `dev`.
- **Local Signed Releases (`scripts/local_release.py`)** — builds and signs official releases (`v*` / `-beta.*`) using Synergentic's local infrastructure (`griffin` + `fenrir`) without ever exporting private keys or running self-hosted runners on a public repo.

---

## 1. Machine Roles & Prerequisites

| Platform | Build Host | Signing Mechanism | Output Assets |
| --- | --- | --- | --- |
| **Windows** | Local Windows PC | Physical SSL.com USB/HSM token via `ai_root_fenrir` (`holaryn_codesign.py sign-local`) | `WardenDB-Setup-*.exe`, `WardenDB-*-win-x64.zip` |
| **macOS** | `ai_juan_griffin` (Mac Studio arm64) | `synergentic-macos-sign` (`Developer ID Application: Synergentic, Inc. (LS853T55SH)`) + `notarytool` (`synergentic-notary`) | `WardenDB-*-macos-arm64.dmg`, `WardenDB-*-macos-arm64.zip` |
| **Linux** | `ai_root_fenrir` (Docker `ubuntu:24.04`) | Portable Ubuntu 24.04 glibc container (`packaging/linux/build-linux-docker.sh`) | `WardenDB-*-linux-x86_64.tar.gz` |
| **Python** | Local Windows PC | `uv build` | `wardendb-*.whl`, `wardendb-*.tar.gz`, `SHA256SUMS.txt` |

### Local Workstation Requirements
- `uv`, `git`, `gh` (authenticated to `github.com/synergentic/WardenDB`), `makensis.exe` (NSIS), OpenSSH (`ssh`, `scp`)
- SSH aliases configured for batch mode (`ai_juan_griffin`, `ai_root_fenrir`)

---

## 2. Quick Commands

### Step A — Verify All Build & Signing Hosts (Dry Preflight)
Runs local checks, Docker readiness, `synergentic-macos-sign preflight`, and `holaryn_codesign.py status` without building or recording a signing ledger entry:
```powershell
uv run python scripts/local_release.py --preflight-only
```

### Step B — Build & Stage a Signed Draft Release on GitHub
Creates/pushes your tag first (so `griffin` and `fenrir` build the exact same commit), then builds, signs, notarizes, verifies, and uploads a **Draft** GitHub Release:
```powershell
git push origin v0.1.0-beta.1
uv run python scripts/local_release.py --tag v0.1.0-beta.1 --ref v0.1.0-beta.1 --draft
```

### Step C — Publish a Live Signed Release to `synergentic/WardenDB`
```powershell
git push origin v0.1.0
uv run python scripts/local_release.py --tag v0.1.0 --ref v0.1.0 --publish
```

### Partial / Local-Only Runs
```powershell
# Stage signed Windows + macOS artifacts locally without uploading to GitHub
uv run python scripts/local_release.py --tag v0.1.0 --platforms windows,macos

# Build Windows only and sign via Fenrir directly
.\build-win.ps1 -Clean -SignViaFenrir -SignReason "WardenDB v0.1.0 Windows release"
```

---

## 3. Verifying Signatures Locally

- **Windows (PowerShell):**
  ```powershell
  Get-AuthenticodeSignature .\dist\release\v0.1.0\WardenDB-Setup-0.1.0-win-x64.exe
  ```
- **macOS (`griffin`):**
  ```bash
  synergentic-macos-sign verify dist/WardenDB-0.1.0-macos-arm64.dmg
  spctl -a -vvv -t install dist/WardenDB-0.1.0-macos-arm64.dmg
  ```
