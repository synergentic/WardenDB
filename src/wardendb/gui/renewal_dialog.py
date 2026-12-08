"""Dialog prompting the owner to renew an expired SSO/database session."""

from __future__ import annotations

import threading

import wx

from wardendb.core.engine import WardenEngine
from wardendb.gui.icons import make_app_icon
from wardendb.models import ConnectionHealth


class SessionExpiredDialog(wx.Dialog):
    """Popup informing the owner that a connection expired and offering SSO renewal."""

    def __init__(
        self,
        parent: wx.Window | None,
        engine: WardenEngine,
        health: ConnectionHealth,
    ) -> None:
        super().__init__(
            parent,
            title=f"WardenDB — Renew {health.connection_name} Connection",
            size=(520, 290),
            style=wx.DEFAULT_DIALOG_STYLE | wx.STAY_ON_TOP,
        )
        self.SetIcon(make_app_icon())
        self.engine = engine
        self.health = health
        self.connection_id = health.connection_id

        root = wx.BoxSizer(wx.VERTICAL)

        conn = engine.store.get_by_id(health.connection_id)
        auth_note = (
            f" ({conn.authenticator})" if conn and conn.authenticator else ""
        )
        msg = (
            f"Your {health.db_type.display_name} connection '{health.connection_name}'"
            f"{auth_note} has expired. Renew the connection now so your AI agents can "
            "continue querying without interruption."
        )
        prompt_lbl = wx.StaticText(self, label=msg)
        font = prompt_lbl.GetFont()
        font.SetPointSize(font.GetPointSize() + 1)
        font.MakeBold()
        prompt_lbl.SetFont(font)
        prompt_lbl.Wrap(480)
        root.Add(prompt_lbl, 0, wx.ALL | wx.EXPAND, 14)

        if health.waiting_agents:
            agents_str = ", ".join(health.waiting_agents)
            wait_lbl = wx.StaticText(
                self,
                label=f"Paused agent(s) waiting for renewal: {agents_str}",
            )
            wait_lbl.Wrap(480)
            root.Add(wait_lbl, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 14)

        if health.last_error:
            err_lbl = wx.StaticText(self, label=f"Details: {health.last_error}")
            err_lbl.Wrap(480)
            root.Add(err_lbl, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 14)

        self.status_lbl = wx.StaticText(self, label="")
        root.Add(self.status_lbl, 0, wx.LEFT | wx.RIGHT | wx.EXPAND, 14)
        root.AddStretchSpacer()

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_renew = wx.Button(self, label="Renew Connection Now")
        self.btn_snooze = wx.Button(self, label="Remind Me in 15 Min")
        self.btn_dismiss = wx.Button(self, label="Dismiss")

        self.btn_renew.Bind(wx.EVT_BUTTON, self._on_renew)
        self.btn_snooze.Bind(wx.EVT_BUTTON, self._on_snooze)
        self.btn_dismiss.Bind(wx.EVT_BUTTON, self._on_dismiss)

        btn_row.Add(self.btn_renew, 0, wx.RIGHT, 8)
        btn_row.Add(self.btn_snooze, 0, wx.RIGHT, 8)
        btn_row.Add(self.btn_dismiss, 0)
        root.Add(btn_row, 0, wx.ALL | wx.ALIGN_RIGHT, 14)

        self.SetSizer(root)
        self.CentreOnScreen()

    def _set_busy(self, busy: bool, status_text: str = "") -> None:
        self.btn_renew.Enable(not busy)
        self.btn_snooze.Enable(not busy)
        self.btn_dismiss.Enable(not busy)
        self.status_lbl.SetLabel(status_text)
        self.Layout()

    def _on_renew(self, _evt: wx.CommandEvent) -> None:
        self._set_busy(True, "Opening browser / re-authenticating session...")

        def _worker() -> None:
            import anyio

            try:
                ok, msg = anyio.run(self.engine.renew_connection, self.connection_id)
            except Exception as exc:
                ok, msg = False, str(exc)

            def _finish() -> None:
                if not self:
                    return
                if ok:
                    if self.IsModal():
                        self.EndModal(wx.ID_OK)
                    else:
                        self.Close()
                else:
                    self._set_busy(False, f"Renewal failed: {msg}")

            wx.CallAfter(_finish)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_snooze(self, _evt: wx.CommandEvent) -> None:
        self.engine.dismiss_renewal(self.connection_id, snooze_minutes=15)
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)
        else:
            self.Close()

    def _on_dismiss(self, _evt: wx.CommandEvent) -> None:
        self.engine.dismiss_renewal(self.connection_id, snooze_minutes=0)
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)
        else:
            self.Close()
