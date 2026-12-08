"""MCP 2.x Server exposing owner-approved database tools to AI agents."""

from __future__ import annotations

import json
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from wardendb import __version__
from wardendb.adapters import SessionExpiredError
from wardendb.core.engine import AccessDeniedError, WardenEngine


def _resolve_agent_name(agent_name: str | None, ctx: Context | None) -> str:
    if agent_name and agent_name.strip():
        return agent_name.strip()
    if ctx is not None:
        client_params = getattr(ctx.session, "client_params", None)
        client_info = getattr(client_params, "clientInfo", None)
        name = getattr(client_info, "name", None)
        if name and str(name).strip():
            return str(name).strip()
    return "MCP Agent"


def _to_json(data: Any) -> str:
    return json.dumps(data, indent=2, default=str)


def create_mcp_server(engine: WardenEngine) -> MCPServer:
    """Create and configure the WardenDB MCPServer instance."""
    mcp = MCPServer(
        name="WardenDB",
        version=__version__,
        instructions=(
            "WardenDB is a human-in-the-loop database gateway. "
            "First call list_connections to see available database connections. "
            "Then call request_access(connection_name=..., agent_name=..., reason=...) "
            "to request owner approval. Once granted, use list_databases, list_tables, "
            "describe_table, execute_query (SQL databases), or execute_mongodb_operation (MongoDB)."
        ),
    )

    @mcp.tool()
    async def list_connections() -> str:
        """List database connections configured by the owner (without credentials)."""
        return _to_json({"connections": engine.list_connections_for_agent()})

    @mcp.tool()
    async def request_access(
        connection_name: str,
        agent_name: str | None = None,
        reason: str | None = None,
        ctx: Context | None = None,
    ) -> str:
        """Request owner permission to access a configured database connection."""
        resolved_agent = _resolve_agent_name(agent_name, ctx)
        result = await engine.request_access(
            agent_name=resolved_agent,
            connection_name=connection_name,
            reason=reason,
        )
        return _to_json(result)

    @mcp.tool()
    async def get_access_status(
        connection_name: str,
        agent_name: str | None = None,
        ctx: Context | None = None,
    ) -> str:
        """Check current granted databases and permissions for a connection."""
        resolved_agent = _resolve_agent_name(agent_name, ctx)
        return _to_json(engine.get_access_status(resolved_agent, connection_name))

    @mcp.tool()
    async def list_databases(
        connection_name: str,
        agent_name: str | None = None,
        ctx: Context | None = None,
    ) -> str:
        """List databases on a connection that the owner granted access to."""
        resolved_agent = _resolve_agent_name(agent_name, ctx)
        try:
            dbs = await engine.list_databases(resolved_agent, connection_name)
        except (AccessDeniedError, SessionExpiredError, ValueError) as exc:
            raise ToolError(str(exc)) from exc
        return _to_json({"connection": connection_name, "databases": dbs})

    @mcp.tool()
    async def list_tables(
        connection_name: str,
        database: str,
        schema: str | None = None,
        agent_name: str | None = None,
        ctx: Context | None = None,
    ) -> str:
        """List tables or collections in an authorized database."""
        resolved_agent = _resolve_agent_name(agent_name, ctx)
        try:
            tables = await engine.list_tables(resolved_agent, connection_name, database, schema)
        except (AccessDeniedError, SessionExpiredError, ValueError) as exc:
            raise ToolError(str(exc)) from exc
        return _to_json({"database": database, "tables": tables})

    @mcp.tool()
    async def describe_table(
        connection_name: str,
        database: str,
        table: str,
        schema: str | None = None,
        agent_name: str | None = None,
        ctx: Context | None = None,
    ) -> str:
        """Inspect columns/schema of a table or collection in an authorized database."""
        resolved_agent = _resolve_agent_name(agent_name, ctx)
        try:
            columns = await engine.describe_table(
                resolved_agent, connection_name, database, table, schema
            )
        except (AccessDeniedError, SessionExpiredError, ValueError) as exc:
            raise ToolError(str(exc)) from exc
        return _to_json({"database": database, "table": table, "columns": columns})

    @mcp.tool()
    async def execute_query(
        connection_name: str,
        database: str,
        query: str,
        max_rows: int = 200,
        agent_name: str | None = None,
        ctx: Context | None = None,
    ) -> str:
        """Execute a SQL query/statement on an authorized SQL database."""
        resolved_agent = _resolve_agent_name(agent_name, ctx)
        try:
            result = await engine.execute_query(
                resolved_agent, connection_name, database, query, max_rows=max_rows
            )
        except (AccessDeniedError, SessionExpiredError, ValueError, NotImplementedError) as exc:
            raise ToolError(str(exc)) from exc
        return result.model_dump_json(indent=2, exclude_none=True)

    @mcp.tool()
    async def execute_mongodb_operation(
        connection_name: str,
        database: str,
        operation: str,
        collection: str | None = None,
        payload: dict[str, Any] | None = None,
        max_rows: int = 200,
        agent_name: str | None = None,
        ctx: Context | None = None,
    ) -> str:
        """Execute a MongoDB operation (find, aggregate, insert_one, etc.) on an authorized DB."""
        resolved_agent = _resolve_agent_name(agent_name, ctx)
        try:
            result = await engine.execute_mongodb_operation(
                resolved_agent,
                connection_name,
                database,
                operation,
                collection=collection,
                payload=payload,
                max_rows=max_rows,
            )
        except (AccessDeniedError, SessionExpiredError, ValueError, NotImplementedError) as exc:
            raise ToolError(str(exc)) from exc
        return result.model_dump_json(indent=2, exclude_none=True)

    @mcp.tool()
    async def revoke_my_access(
        connection_name: str,
        agent_name: str | None = None,
        ctx: Context | None = None,
    ) -> str:
        """Voluntarily revoke this agent's active access grant for a connection."""
        resolved_agent = _resolve_agent_name(agent_name, ctx)
        return _to_json(engine.revoke_access(resolved_agent, connection_name))

    return mcp
