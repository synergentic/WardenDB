"""Main wxPython application loop coordinating tray icon, approval popups, and monitor."""

from __future__ import annotations

import wx

from mydbmcp.config import AppConfig
from mydbmcp.core.engine import MyDBEngine
from mydbmcp.core.events import BusMessage
from mydbmcp.gui.about_dialog import AboutDialog
from mydbmcp.gui.approval_dialog import AccessRequestDialog
from mydbmcp.gui.connections_dialog import ConnectionsDialog
from mydbmcp.gui.monitor_frame import ActivityMonitorFrame
from mydbmcp.gui.sessions_dialog import SessionsDialog
from mydbmcp.gui.tray import MyDBMCPTaskBarIcon
from mydbmcp.mcp_server.runner import ServerThread
from mydbmcp.models import AccessLevel, AccessRequest, ActivityEvent


class MyDBMCPApp(wx.App):
    """wxPython application hosting the system tray / menu bar and live observability UI."""

    def __init__(
        self,
        engine: MyDBEngine,
        config: AppConfig,
        show_monitor_on_start: bool = False,
    ) -> None:
        self.engine = engine
        self.config = config
        self._show_monitor_on_start = show_monitor_on_start
        self._server_thread: ServerThread | None = None
        self._tray: MyDBMCPTaskBarIcon | None = None
        self._monitor: ActivityMonitorFrame | None = None
        self._open_approval_dialogs: dict[str, AccessRequestDialog] = {}
        self._unsub_bus = None
        super().__init__(False)

    def OnInit(self) -> bool:  # noqa: N802 (wxPython override)
        self.SetAppName("MyDBMCP")
        self.SetExitOnFrameDelete(False)

        self._server_thread = ServerThread(self.engine, self.config)
        self._server_thread.start()

        self._tray = MyDBMCPTaskBarIcon(
            engine=self.engine,
            on_open_monitor=self.open_monitor,
            on_open_connections=self.open_connections,
            on_open_sessions=self.open_sessions,
            on_quit=self.quit_app,
            on_open_about=self.open_about,
        )

        tray_available = self._tray.IsAvailable()
        self._monitor = ActivityMonitorFrame(
            engine=self.engine,
            on_open_connections=self.open_connections,
            on_open_sessions=self.open_sessions,
            hide_on_close=tray_available,
        )
        if not tray_available:
            self._monitor.Bind(wx.EVT_CLOSE, lambda _e: self.quit_app())

        self._unsub_bus = self.engine.event_bus.subscribe_sync(self._on_bus_message)

        if self._show_monitor_on_start or not tray_available:
            self.open_monitor()

        return True

    def _on_bus_message(self, msg: BusMessage) -> None:
        wx.CallAfter(self._handle_bus_message_ui, msg)

    def _handle_bus_message_ui(self, msg: BusMessage) -> None:
        if msg.event_type == "activity":
            event = ActivityEvent.model_validate(msg.payload)
            if self._monitor is not None:
                self._monitor.append_event(event)
        elif msg.event_type == "approval_requested":
            if self._tray is not None:
                self._tray.refresh_status()
            req = AccessRequest.model_validate(msg.payload)
            self._prompt_owner_for_request(req)
        elif msg.event_type == "approval_resolved":
            req_id = msg.payload.get("request_id")
            if req_id and req_id in self._open_approval_dialogs:
                dlg = self._open_approval_dialogs.pop(req_id, None)
                if dlg:
                    dlg.EndModal(wx.ID_CANCEL)
            decision = msg.payload.get("decision") or {}
            if decision.get("access_level") in (AccessLevel.ALL.value, AccessLevel.LIMITED.value):
                # Automatically display the live scrolling monitor when an agent is granted access.
                self.open_monitor()
            if self._tray is not None:
                self._tray.refresh_status()
            if self._monitor is not None:
                self._monitor.refresh_status_banner()
        elif msg.event_type == "grants_changed":
            if self._tray is not None:
                self._tray.refresh_status()
            if self._monitor is not None:
                self._monitor.refresh_status_banner()

    def _prompt_owner_for_request(self, req: AccessRequest) -> None:
        dlg = AccessRequestDialog(self._monitor, self.engine, req)
        self._open_approval_dialogs[req.request_id] = dlg
        try:
            dlg.Raise()
            dlg.RequestUserAttention()
            result = dlg.ShowModal()
            # Only resolve if still pending (it may have been resolved via Web UI).
            still_pending = any(
                p.request_id == req.request_id
                for p in self.engine.access_manager.list_pending_requests()
            )
            if still_pending:
                if result == wx.ID_OK:
                    self.engine.access_manager.resolve_approval(req.request_id, dlg.decision)
                else:
                    self.engine.access_manager.cancel_pending(req.request_id)
        finally:
            self._open_approval_dialogs.pop(req.request_id, None)
            dlg.Destroy()

    def open_monitor(self) -> None:
        """Show and raise the live Activity Monitor frame."""
        if self._monitor is None:
            return
        self._monitor.refresh_status_banner()
        if not self._monitor.IsShown():
            self._monitor.Show()
        if self._monitor.IsIconized():
            self._monitor.Iconize(False)
        self._monitor.Raise()

    def open_connections(self) -> None:
        """Open the Manage Connections dialog."""
        dlg = ConnectionsDialog(self._monitor, self.engine)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def open_sessions(self) -> None:
        """Open the Active Agent Sessions dialog."""
        dlg = SessionsDialog(self._monitor, self.engine)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def open_about(self) -> None:
        """Open the About MyDBMCP dialog."""
        dlg = AboutDialog(self._monitor)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def quit_app(self) -> None:
        """Shut down the MCP HTTP server, remove tray icon, and exit."""
        if self._unsub_bus is not None:
            self._unsub_bus()
            self._unsub_bus = None
        if self._server_thread is not None:
            self._server_thread.stop()
            self._server_thread = None
        if self._tray is not None:
            self._tray.RemoveIcon()
            self._tray.Destroy()
            self._tray = None
        if self._monitor is not None:
            self._monitor.Destroy()
            self._monitor = None
        self.ExitMainLoop()


def run_gui(engine: MyDBEngine, config: AppConfig, show_monitor_on_start: bool = False) -> int:
    """Launch the wxPython desktop application."""
    app = MyDBMCPApp(engine=engine, config=config, show_monitor_on_start=show_monitor_on_start)
    app.MainLoop()
    return 0
