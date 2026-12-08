"""Application configuration for WardenDB."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from pydantic import BaseModel, Field


def default_config_dir() -> Path:
    """Return the OS-appropriate configuration directory for WardenDB."""
    env_dir = os.environ.get("WARDENDB_CONFIG_DIR")
    if env_dir:
        return Path(env_dir).expanduser()

    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "WardenDB"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "WardenDB"

    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "wardendb"


class AppConfig(BaseModel):
    """Runtime settings for the WardenDB server and UI."""

    host: str = Field(default_factory=lambda: os.environ.get("WARDENDB_HOST", "127.0.0.1"))
    port: int = Field(default_factory=lambda: int(os.environ.get("WARDENDB_PORT", "8765")))
    headless: bool = Field(
        default_factory=lambda: (
            os.environ.get("WARDENDB_HEADLESS", "").lower() in ("1", "true", "yes")
        )
    )
    config_dir: Path = Field(default_factory=default_config_dir)
    approval_timeout_seconds: float = Field(
        default_factory=lambda: float(os.environ.get("WARDENDB_APPROVAL_TIMEOUT", "120.0"))
    )
    health_check_interval_seconds: float = Field(
        default_factory=lambda: float(os.environ.get("WARDENDB_HEALTH_CHECK_INTERVAL", "300.0"))
    )
    renewal_timeout_seconds: float = Field(
        default_factory=lambda: float(os.environ.get("WARDENDB_RENEWAL_TIMEOUT", "180.0"))
    )
    max_rows: int = 200

    @property
    def base_url(self) -> str:
        """Return the base HTTP URL for the local server."""
        connect_host = "127.0.0.1" if self.host in ("0.0.0.0", "::") else self.host
        return f"http://{connect_host}:{self.port}"

    @property
    def mcp_url(self) -> str:
        """Return the Streamable HTTP MCP endpoint URL."""
        return f"{self.base_url}/mcp"
