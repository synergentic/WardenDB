"""System tray (Windows/Linux) and menu bar (macOS) integration for WardenDB."""

from __future__ import annotations

import sys
import webbrowser
from typing import Callable

import wx
import wx.adv

from wardendb import DISPLAY_VERSION
from wardendb.core.engine import WardenEngine
from wardendb.gui.icons import TrayState, make_tray_icon


def format_tray_tooltip(engine: WardenEngine) -> tuple[str, TrayState]:
    """Compute tray tooltip and icon state from pending approvals, expirations, and grants."""
    pending = engine.access_manager.list_pending_requests()
    if pending:
        req = pending[0]
        extra = f" (+{len(pending) - 1} more)" if len(pending) > 1 else ""
        target = f"{req.db_type.display_name} {req.connection_name}"
        return (
            f"Approval needed: {req.agent_name} -> {target}{extra}",
            "pending",
        )

    expired = engine.health_manager.list_expired()
    if expired:
        first = expired[0]
        extra = f" (+{len(expired) - 1} more)" if len(expired) > 1 else ""
        target = f"{first.db_type.display_name} {first.connection_name}"
        return (
            f"Session expired: {target}{extra} — Click to renew",
            "expired",
        )

    active = engine.access_manager.get_active_summary()
    if active:
        agent, target = active[0]
        extra = f" (+{len(active) - 1} more)" if len(active) > 1 else ""
        return f"{agent} / {target}{extra}", "active"

    return f"WardenDB — Idle ({engine.config.base_url})", "idle"


class WardenDBTaskBarIcon(wx.adv.TaskBarIcon):
    """Cross-platform tray / macOS menu bar icon displaying connected agent & DB."""

    def __init__(
        self,
        engine: WardenEngine,
        on_open_monitor: Callable[[], None],
        on_open_connections: Callable[[], None],
        on_open_sessions: Callable[[], None],
        on_quit: Callable[[], None],
        on_open_about: Callable[[], None] | None = None,
        on_renew_connection: Callable[[str], None] | None = None,
    ) -> None:
        icon_type = (
            wx.adv.TBI_CUSTOM_STATUSITEM
            if sys.platform == "darwin" and hasattr(wx.adv, "TBI_CUSTOM_STATUSITEM")
            else wx.adv.TBI_DEFAULT_TYPE
        )
        super().__init__(icon_type)
        self.engine = engine
        self._on_open_monitor = on_open_monitor
        self._on_open_connections = on_open_connections
        self._on_open_sessions = on_open_sessions
        self._on_quit = on_quit
        self._on_open_about = on_open_about
        self._on_renew_connection = on_renew_connection
        self._renew_menu_ids: dict[int, str] = {}

        self._id_monitor = wx.NewIdRef()
        self._id_connections = wx.NewIdRef()
        self._id_sessions = wx.NewIdRef()
        self._id_web = wx.NewIdRef()
        self._id_about = wx.NewIdRef()
        self._id_quit = wx.NewIdRef()

        self.Bind(wx.adv.EVT_TASKBAR_LEFT_DCLICK, lambda _evt: self._on_open_monitor())
        self.Bind(wx.EVT_MENU, lambda _evt: self._on_open_monitor(), id=self._id_monitor)
        self.Bind(wx.EVT_MENU, lambda _evt: self._on_open_connections(), id=self._id_connections)
        self.Bind(wx.EVT_MENU, lambda _evt: self._on_open_sessions(), id=self._id_sessions)
        self.Bind(
            wx.EVT_MENU,
            lambda _evt: webbrowser.open(self.engine.config.base_url),
            id=self._id_web,
        )
        if self._on_open_about is not None:
            self.Bind(wx.EVT_MENU, lambda _evt: self._on_open_about(), id=self._id_about)
        self.Bind(wx.EVT_MENU, lambda _evt: self._on_quit(), id=self._id_quit)

        self.refresh_status()

    def refresh_status(self) -> None:
        """Update icon image and tooltip text to reflect active agent/DB connections."""
        tooltip, state = format_tray_tooltip(self.engine)
        self.SetIcon(make_tray_icon(state), tooltip)

    def CreatePopupMenu(self) -> wx.Menu:
        """Build the context menu dynamically on click."""
        menu = wx.Menu()
        tooltip, _ = format_tray_tooltip(self.engine)
        status_item = menu.Append(wx.ID_ANY, tooltip)
        status_item.Enable(False)

        active = self.engine.access_manager.get_active_summary()
        if len(active) > 1:
            for agent, target in active[1:]:
                extra_item = menu.Append(wx.ID_ANY, f"  • {agent} / {target}")
                extra_item.Enable(False)

        menu.AppendSeparator()
        self._renew_menu_ids.clear()
        expired = self.engine.health_manager.list_expired()
        if expired and self._on_renew_connection is not None:
            for h in expired:
                item_id = wx.NewId()
                self._renew_menu_ids[item_id] = h.connection_id
                menu.Append(
                    item_id,
                    f"Renew Expired Connection: {h.db_type.display_name} {h.connection_name}...",
                )
                self.Bind(wx.EVT_MENU, self._on_renew_menu_click, id=item_id)
            menu.AppendSeparator()

        menu.Append(self._id_monitor, "Open Activity Monitor")
        menu.Append(self._id_connections, "Manage Connections...")
        menu.Append(self._id_sessions, "Active Agent Sessions...")
        menu.Append(self._id_web, "Open Web Dashboard in Browser")
        menu.AppendSeparator()
        if self._on_open_about is not None:
            menu.Append(self._id_about, "About WardenDB...")
        ver_item = menu.Append(wx.ID_ANY, f"Version: {DISPLAY_VERSION}")
        ver_item.Enable(False)
        menu.AppendSeparator()
        menu.Append(self._id_quit, "Quit WardenDB")
        return menu

    def _on_renew_menu_click(self, evt: wx.CommandEvent) -> None:
        conn_id = self._renew_menu_ids.get(evt.GetId())
        if conn_id and self._on_renew_connection is not None:
            self._on_renew_connection(conn_id)
