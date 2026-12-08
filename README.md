# WardenDB

**WardenDB** is a cross-platform agentic database gateway and live observability monitor built with Python, **wxPython**, **MCP**, and **uv**.

It lets AI agents (such as Gemini, Claude, or Cursor) request access to databases you are already authenticated with, prompts you with **Allow All / Allow Limited / Deny**, enforces database- and operation-level permissions per engine, and streams a live scrolling view of everything the agent sends and receives.

---

## Features

- **Human-in-the-Loop Access Control**:
  - When an agent requests access (e.g., `Gemini` asking for Snowflake `xyz`), a top-most dialog asks:
    - **Allow All** — full access to the connection
    - **Allow Limited** — choose exact **databases** and **database-specific permissions** (`Select`, `Insert`, `Update`, `Delete`, `Create Schema`, `Create Table`, `Create Database`, etc.)
    - **Deny** — reject access
- **6 Database Engines**:
  - **SQLite** (single file or directory of `.db`/`.sqlite` files)
  - **PostgreSQL**
  - **MySQL**
  - **Snowflake** (password, key-pair, or Okta/browser SSO `externalbrowser` with persistent `client_session_keep_alive`, automatic expiration detection, and one-click owner renewal notifications + `~/.snowflake/connections.toml` import)
  - **SQL Server (MSSQL)**
  - **MongoDB** (document operations: `find`, `aggregate`, `count`, `insert`, `update`, `delete`, etc.)
- **Live Scrolling Observability Monitor**:
  - Automatically appears when an agent is granted access, showing every query/operation sent by the agent and the exact rows/JSON or policy block returned.
- **Cross-Platform Tray / Menu Bar + Docker Web UI**:
  - **Windows**: System tray icon showing active agent & connection (e.g., `Gemini / Snowflake xyz`).
  - **macOS**: Menu bar status item (`TBI_CUSTOM_STATUSITEM`).
  - **Linux**: System tray icon (with automatic fallback to the Activity Monitor window or Web Dashboard if no tray is present).
  - **Docker / Headless**: Built-in Web Dashboard (`http://localhost:8765/`) with live SSE monitor, approval modal, and connection management.

---

## Quick Start with `uv`

```bash
# 1. Install dependencies (Python 3.15 + wxPython + DB drivers)
uv sync

# 2. Launch the desktop tray app (with a demo SQLite DB ready to test)
uv run wardendb --demo-sqlite

# Or open the Activity Monitor window immediately on launch:
uv run wardendb --demo-sqlite --show-monitor

# Or run headless with the built-in Web Dashboard:
uv run wardendb --headless --demo-sqlite
```

---

## Connecting AI Agents

WardenDB exposes a Streamable HTTP MCP endpoint at:

```text
http://127.0.0.1:8765/mcp
```

For MCP clients that only support `stdio` (like Claude Desktop or older Gemini/Cursor configs), use the built-in `wardendb-bridge`:

```json
{
  "mcpServers": {
    "wardendb": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/WardenDB", "wardendb-bridge", "--url", "http://127.0.0.1:8765/mcp"]
    }
  }
}
```

### MCP Tools Exposed to Agents

- `list_connections` — see configured connection names and types (no secrets)
- `request_access` — trigger owner approval popup for a connection
- `get_access_status` — inspect granted databases and permissions
- `list_databases` — list authorized databases
- `list_tables` — list tables/collections in an authorized database
- `describe_table` — inspect columns/fields
- `execute_query` — execute SQL (parsed & checked by `sqlglot` policy engine)
- `execute_mongodb_operation` — execute MongoDB operations (`find`, `aggregate`, etc.)
- `revoke_my_access` — drop active grant

---

## Docker (Headless + Web UI)

```bash
# Pass branch/commit metadata so Docker reports exact build versions:
WARDENDB_BRANCH=$(git rev-parse --abbrev-ref HEAD) WARDENDB_COMMIT=$(git rev-parse --short=7 HEAD) docker compose up --build
```

Then open `http://localhost:8765/` for the Web Dashboard and point MCP agents at `http://localhost:8765/mcp`.

---

## Building Windows Binaries & Installer

Prebuilt installers and binaries for **Windows**, **macOS**, and **Linux** are built automatically via GitHub Actions on Releases. (Initial test builds are unsigned; see [docs/SIGNING.md](docs/SIGNING.md) for code signing & notarization setup.)

From the repository root on Windows (requires `uv` and [NSIS](https://nsis.sourceforge.io/) for the `.exe` installer):

```powershell
# Build WardenDB.exe, wardendb-bridge.exe, portable ZIP, and NSIS Setup installer:
.\build-win.ps1 -Clean
# Or from cmd.exe:
build-win.cmd -Clean
```

Artifacts are written to `dist\`:
- `dist\WardenDB\WardenDB.exe` — Windows system tray desktop app
- `dist\WardenDB\wardendb-bridge.exe` — Stdio MCP bridge CLI
- `dist\WardenDB-<version>-win-x64.zip` — Portable bundle
- `dist\WardenDB-Setup-<version>-win-x64.exe` — Per-user Windows NSIS installer

---

## Versioning & Releases

WardenDB uses [version.toml](version.toml) as the single source of truth for the target base version (`0.1.0`), automatically resolving branch, tag, and commit metadata:

| Branch / Tag | Display Version | PEP 440 Package Version |
| :--- | :--- | :--- |
| `dev` (or feature branch) | `v0.1.0-dev+<sha>` (plus `-dirty` if modified) | `0.1.0.dev<N>+g<sha>` |
| `beta` (tagged) | `v0.1.0-beta.1`, `v0.1.0-beta.2`, ... | `0.1.0b1`, `0.1.0b2`, ... |
| `beta` (untagged commits) | `v0.1.0-beta.<next>+<sha>` | `0.1.0b<next>.dev<N>+g<sha>` |
| `main` (or `v0.1.0` tag) | `v0.1.0` | `0.1.0` |

Check version info or cut releases:

```bash
uv run wardendb --version
uv run wardendb version --json
uv run python scripts/release.py show
uv run python scripts/release.py tag-beta --dry-run
uv run python scripts/release.py tag-release --dry-run
```

---

## Development & Tests

```bash
uv run ruff check src tests scripts hatch_build.py
uv run pytest -v
```

---

## License

Licensed under the [Apache License 2.0](LICENSE) — Copyright 2026 Synergentic, Inc.
