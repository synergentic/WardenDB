# WardenDB Architecture

## Overview

WardenDB separates **agent transport (MCP)**, **human approval & policy enforcement**, **database execution**, and **observability UI** into clean, thread-safe layers:

```text
AI Agent (HTTP / stdio via wardendb-bridge)
        │
        ▼
  MCPServer (Streamable HTTP at /mcp)
        │
        ▼
    WardenEngine ──► AccessManager (Pending Futures & Active Grants)
        │               ▲
        ├──► PolicyEngine (sqlglot AST check + MongoDB op check)
        ├──► DatabaseAdapter (SQLite / Postgres / MySQL / Snowflake / MSSQL / MongoDB)
        └──► EventBus ──► wxPython UI (Tray + Popups + Scrolling Monitor)
                      └──► FastAPI Web Dashboard (SSE + REST fallback for Docker)
```

## Security Model

1. **Credential Isolation**: Plaintext passwords, private key paths, and URIs are stored in the OS keyring (`keyring`) or a Fernet-encrypted local vault (`secrets.enc`), never serialized into `connections.json` or MCP tool responses.
2. **Fail-Closed Policy Engine**: Under `Allow Limited`, every SQL statement is parsed via `sqlglot` using the target engine's dialect. Multi-statement scripts, nested DML inside CTEs, cross-database table references, and unrecognized SQL constructs are checked and blocked if any required permission or target database was not explicitly approved.
3. **Full Observability**: Every access request, grant decision, SQL/MongoDB payload, result, error, and policy block emits an `ActivityEvent` to `EventBus` for real-time display.
