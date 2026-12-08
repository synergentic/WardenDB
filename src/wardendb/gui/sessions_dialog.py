"""Active agent sessions dialog and MCP client setup snippets."""

from __future__ import annotations

import json

import wx

from wardendb.core.engine import WardenEngine
from wardendb.gui.approval_dialog import LimitedPermissionsDialog
from wardendb.gui.icons import make_app_icon
from wardendb.models import AccessGrant, AccessLevel


class SessionsDialog(wx.Dialog):
    """View, modify, or revoke active agent grants and copy MCP setup config."""

    def __init__(self, parent: wx.Window | None, engine: WardenEngine) -> None:
        super().__init__(
            parent,
            title="WardenDB — Active Agent Sessions & MCP Setup",
            size=(760, 520),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.SetIcon(make_app_icon())
        self.engine = engine
        self._grants: list[AccessGrant] = []

        root = wx.BoxSizer(wx.VERTICAL)

        self.list_ctrl = wx.ListCtrl(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SUNKEN)
        self.list_ctrl.InsertColumn(0, "Agent", width=110)
        self.list_ctrl.InsertColumn(1, "Connection", width=140)
        self.list_ctrl.InsertColumn(2, "Level", width=80)
        self.list_ctrl.InsertColumn(3, "Allowed Databases", width=170)
        self.list_ctrl.InsertColumn(4, "Allowed Permissions", width=220)
        root.Add(self.list_ctrl, 1, wx.EXPAND | wx.ALL, 12)

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        btn_edit = wx.Button(self, label="Edit Permissions...")
        btn_revoke = wx.Button(self, label="Revoke Access")
        btn_edit.Bind(wx.EVT_BUTTON, self._on_edit)
        btn_revoke.Bind(wx.EVT_BUTTON, self._on_revoke)
        btn_row.Add(btn_edit, 0, wx.RIGHT, 8)
        btn_row.Add(btn_revoke, 0)
        root.Add(btn_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        setup_box = wx.StaticBoxSizer(wx.VERTICAL, self, "Connect an AI Agent (MCP)")
        snippet = json.dumps(
            {
                "streamable_http_url": self.engine.config.mcp_url,
                "stdio_bridge": {
                    "command": "uv",
                    "args": ["run", "wardendb-bridge", "--url", self.engine.config.mcp_url],
                },
            },
            indent=2,
        )
        self.snippet_ctrl = wx.TextCtrl(
            self,
            value=snippet,
            style=wx.TE_MULTILINE | wx.TE_READONLY,
            size=(-1, 130),
        )
        self.snippet_ctrl.SetFont(
            wx.Font(9, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL)
        )
        setup_box.Add(self.snippet_ctrl, 1, wx.EXPAND | wx.ALL, 4)
        root.Add(setup_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        close_btn = wx.Button(self, wx.ID_CLOSE, label="Close")
        close_btn.Bind(wx.EVT_BUTTON, lambda _e: self.EndModal(wx.ID_OK))
        root.Add(close_btn, 0, wx.ALL | wx.ALIGN_RIGHT, 12)

        self.SetSizer(root)
        self.CentreOnScreen()
        self.refresh_grants()

    def refresh_grants(self) -> None:
        """Reload active grants from AccessManager."""
        self.list_ctrl.DeleteAllItems()
        self._grants = self.engine.access_manager.list_grants()
        for grant in self._grants:
            idx = self.list_ctrl.InsertItem(self.list_ctrl.GetItemCount(), grant.agent_name)
            self.list_ctrl.SetItem(idx, 1, f"{grant.db_type.display_name} {grant.connection_name}")
            self.list_ctrl.SetItem(idx, 2, grant.access_level.value.upper())
            dbs = (
                "All Databases"
                if grant.access_level == AccessLevel.ALL
                else ", ".join(grant.allowed_databases)
            )
            perms = (
                "All Permissions"
                if grant.access_level == AccessLevel.ALL
                else ", ".join(p.value for p in grant.allowed_permissions)
            )
            self.list_ctrl.SetItem(idx, 3, dbs)
            self.list_ctrl.SetItem(idx, 4, perms)

    def _selected_grant(self) -> AccessGrant | None:
        idx = self.list_ctrl.GetFirstSelected()
        if 0 <= idx < len(self._grants):
            return self._grants[idx]
        return None

    def _on_edit(self, _evt: wx.CommandEvent) -> None:
        grant = self._selected_grant()
        if not grant:
            return
        dlg = LimitedPermissionsDialog(
            parent=self,
            engine=self.engine,
            connection_id=grant.connection_id,
            connection_name=grant.connection_name,
            db_type=grant.db_type,
            agent_name=grant.agent_name,
            selected_databases=grant.allowed_databases,
            selected_permissions=grant.allowed_permissions,
        )
        try:
            if dlg.ShowModal() == wx.ID_OK:
                self.engine.access_manager.update_grant(
                    grant.grant_id,
                    AccessLevel.LIMITED,
                    dlg.get_selected_databases(),
                    dlg.get_selected_permissions(),
                )
                self.refresh_grants()
        finally:
            dlg.Destroy()

    def _on_revoke(self, _evt: wx.CommandEvent) -> None:
        grant = self._selected_grant()
        if not grant:
            return
        self.engine.access_manager.revoke_grant(grant.grant_id)
        self.refresh_grants()
