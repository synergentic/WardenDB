"""Live scrolling Activity Monitor frame showing everything agents send and receive."""

from __future__ import annotations

import json
from typing import Callable

import wx

from wardendb import DISPLAY_VERSION
from wardendb.core.engine import WardenEngine
from wardendb.gui.icons import make_app_icon
from wardendb.models import ActivityEvent


class ActivityMonitorFrame(wx.Frame):
    """Real-time scrolling observability window for agent DB requests and responses."""

    def __init__(
        self,
        engine: WardenEngine,
        on_open_connections: Callable[[], None],
        on_open_sessions: Callable[[], None],
        hide_on_close: bool = True,
    ) -> None:
        super().__init__(
            None,
            title=f"WardenDB {DISPLAY_VERSION} — Live Agent Activity Monitor",
            size=(1060, 680),
        )
        self.SetIcon(make_app_icon())
        self.engine = engine
        self._on_open_connections = on_open_connections
        self._on_open_sessions = on_open_sessions
        self._hide_on_close = hide_on_close
        self._events: list[ActivityEvent] = []
        self._paused = False

        panel = wx.Panel(self)
        root = wx.BoxSizer(wx.VERTICAL)

        # Toolbar
        toolbar = wx.BoxSizer(wx.HORIZONTAL)
        self.status_lbl = wx.StaticText(panel, label="Idle — waiting for agent connections")
        font = self.status_lbl.GetFont()
        font.MakeBold()
        self.status_lbl.SetFont(font)
        toolbar.Add(self.status_lbl, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)

        self.btn_connections = wx.Button(panel, label="Connections...")
        self.btn_sessions = wx.Button(panel, label="Active Sessions...")
        self.btn_pause = wx.ToggleButton(panel, label="Pause Auto-Scroll")
        self.btn_clear = wx.Button(panel, label="Clear")
        self.btn_export = wx.Button(panel, label="Export JSON...")

        self.btn_connections.Bind(wx.EVT_BUTTON, lambda _e: self._on_open_connections())
        self.btn_sessions.Bind(wx.EVT_BUTTON, lambda _e: self._on_open_sessions())
        self.btn_pause.Bind(wx.EVT_TOGGLEBUTTON, self._on_toggle_pause)
        self.btn_clear.Bind(wx.EVT_BUTTON, self._on_clear)
        self.btn_export.Bind(wx.EVT_BUTTON, self._on_export)

        for b in (
            self.btn_connections,
            self.btn_sessions,
            self.btn_pause,
            self.btn_clear,
            self.btn_export,
        ):
            toolbar.Add(b, 0, wx.LEFT, 6)

        root.Add(toolbar, 0, wx.EXPAND | wx.ALL, 10)

        # Splitter: scrolling event list (top) + request/response inspector (bottom)
        splitter = wx.SplitterWindow(panel, style=wx.SP_LIVE_UPDATE)

        self.list_ctrl = wx.ListCtrl(
            splitter,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SUNKEN,
        )
        self.list_ctrl.InsertColumn(0, "Time", width=85)
        self.list_ctrl.InsertColumn(1, "Agent", width=110)
        self.list_ctrl.InsertColumn(2, "Connection", width=130)
        self.list_ctrl.InsertColumn(3, "Database", width=110)
        self.list_ctrl.InsertColumn(4, "Action", width=105)
        self.list_ctrl.InsertColumn(5, "Status", width=80)
        self.list_ctrl.InsertColumn(6, "ms", width=65)
        self.list_ctrl.InsertColumn(7, "Agent Request Summary", width=340)
        self.list_ctrl.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_select_row)

        detail_panel = wx.Panel(splitter)
        detail_sizer = wx.BoxSizer(wx.HORIZONTAL)

        req_box = wx.StaticBoxSizer(wx.VERTICAL, detail_panel, "Agent Sent (Request)")
        self.req_text = wx.TextCtrl(
            detail_panel,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL,
        )
        req_box.Add(self.req_text, 1, wx.EXPAND | wx.ALL, 4)

        res_box = wx.StaticBoxSizer(wx.VERTICAL, detail_panel, "Database Returned (Response)")
        self.res_text = wx.TextCtrl(
            detail_panel,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL,
        )
        res_box.Add(self.res_text, 1, wx.EXPAND | wx.ALL, 4)

        mono = wx.Font(
            10,
            wx.FONTFAMILY_TELETYPE,
            wx.FONTSTYLE_NORMAL,
            wx.FONTWEIGHT_NORMAL,
        )
        self.req_text.SetFont(mono)
        self.res_text.SetFont(mono)

        detail_sizer.Add(req_box, 1, wx.EXPAND | wx.RIGHT, 6)
        detail_sizer.Add(res_box, 1, wx.EXPAND)
        detail_panel.SetSizer(detail_sizer)

        splitter.SplitHorizontally(self.list_ctrl, detail_panel, 340)
        splitter.SetMinimumPaneSize(140)
        root.Add(splitter, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        panel.SetSizer(root)
        self.Bind(wx.EVT_CLOSE, self._on_close)

        for ev in self.engine.event_bus.recent_activity(200):
            self.append_event(ev)
        self.refresh_status_banner()

    def refresh_status_banner(self) -> None:
        """Update the top status label with active agent / DB summary."""
        active = self.engine.access_manager.get_active_summary()
        if active:
            summary = ", ".join(f"{agent} / {target}" for agent, target in active)
            self.status_lbl.SetLabel(f"Connected: {summary}")
        else:
            self.status_lbl.SetLabel(f"Idle — MCP endpoint at {self.engine.config.mcp_url}")

    def append_event(self, event: ActivityEvent) -> None:
        """Add an ActivityEvent to the scrolling list and auto-scroll if enabled."""
        self._events.append(event)
        idx = self.list_ctrl.InsertItem(
            self.list_ctrl.GetItemCount(),
            event.timestamp.astimezone().strftime("%H:%M:%S"),
        )
        self.list_ctrl.SetItem(idx, 1, event.agent_name)
        self.list_ctrl.SetItem(idx, 2, f"{event.db_type.display_name} {event.connection_name}")
        self.list_ctrl.SetItem(idx, 3, event.database or "-")
        self.list_ctrl.SetItem(idx, 4, event.action)
        self.list_ctrl.SetItem(idx, 5, event.status.upper())
        self.list_ctrl.SetItem(
            idx, 6, f"{event.duration_ms:.1f}" if event.duration_ms is not None else "-"
        )
        summary = " ".join(event.request_payload.split())
        if len(summary) > 120:
            summary = summary[:117] + "..."
        self.list_ctrl.SetItem(idx, 7, summary)

        if event.status == "ok":
            self.list_ctrl.SetItemTextColour(idx, wx.Colour(22, 163, 74))
        elif event.status == "blocked":
            self.list_ctrl.SetItemTextColour(idx, wx.Colour(217, 119, 6))
        elif event.status == "error":
            self.list_ctrl.SetItemTextColour(idx, wx.Colour(220, 38, 38))

        if not self._paused:
            self.list_ctrl.EnsureVisible(idx)
            self._show_event_detail(event)

    def _show_event_detail(self, event: ActivityEvent) -> None:
        self.req_text.SetValue(event.request_payload)
        self.res_text.SetValue(self._pretty_payload(event.response_payload))

    @staticmethod
    def _pretty_payload(raw: str) -> str:
        try:
            parsed = json.loads(raw)
            return json.dumps(parsed, indent=2, default=str)
        except (ValueError, TypeError):
            return raw

    def _on_select_row(self, evt: wx.ListEvent) -> None:
        idx = evt.GetIndex()
        if 0 <= idx < len(self._events):
            self._show_event_detail(self._events[idx])

    def _on_toggle_pause(self, _evt: wx.CommandEvent) -> None:
        self._paused = self.btn_pause.GetValue()

    def _on_clear(self, _evt: wx.CommandEvent) -> None:
        self._events.clear()
        self.list_ctrl.DeleteAllItems()
        self.req_text.SetValue("")
        self.res_text.SetValue("")

    def _on_export(self, _evt: wx.CommandEvent) -> None:
        with wx.FileDialog(
            self,
            "Export Activity Log",
            defaultFile="wardendb-activity.json",
            wildcard="JSON files (*.json)|*.json",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        payload = [e.model_dump(mode="json") for e in self._events]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)

    def _on_close(self, evt: wx.CloseEvent) -> None:
        if self._hide_on_close and evt.CanVeto():
            evt.Veto()
            self.Hide()
        else:
            evt.Skip()
