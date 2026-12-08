"""Connection management and dynamic per-engine connection editor dialogs."""

from __future__ import annotations

import threading

import wx

from wardendb.core.engine import WardenEngine
from wardendb.gui.icons import make_app_icon
from wardendb.models import ConnectionConfig, ConnectionSecret, DatabaseType
from wardendb.security.importers import discover_local_imports


class ConnectionEditDialog(wx.Dialog):
    """Add or edit a single database connection with engine-appropriate fields."""

    def __init__(
        self,
        parent: wx.Window | None,
        existing: ConnectionConfig | None = None,
    ) -> None:
        title = f"Edit Connection — {existing.name}" if existing else "Add Database Connection"
        super().__init__(
            parent,
            title=title,
            size=(520, 480),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.SetIcon(make_app_icon())
        self.existing = existing
        self._db_types = list(DatabaseType)

        root = wx.BoxSizer(wx.VERTICAL)
        grid = wx.FlexGridSizer(cols=2, vgap=8, hgap=10)
        grid.AddGrowableCol(1, 1)

        self.name_ctrl = wx.TextCtrl(self, value=existing.name if existing else "")
        self.type_choice = wx.Choice(self, choices=[dt.display_name for dt in self._db_types])
        initial_idx = self._db_types.index(existing.db_type) if existing else 0
        self.type_choice.SetSelection(initial_idx)

        self.host_lbl = wx.StaticText(self, label="Host:")
        self.host_ctrl = wx.TextCtrl(
            self,
            value=(
                existing.account
                if existing and existing.db_type == DatabaseType.SNOWFLAKE
                else (existing.host or "")
            )
            if existing
            else "",
        )

        self.port_lbl = wx.StaticText(self, label="Port:")
        self.port_ctrl = wx.TextCtrl(
            self, value=str(existing.port) if existing and existing.port else ""
        )

        self.db_lbl = wx.StaticText(self, label="Database / Path:")
        db_row = wx.BoxSizer(wx.HORIZONTAL)
        self.db_ctrl = wx.TextCtrl(self, value=existing.database or "" if existing else "")
        self.btn_browse = wx.Button(self, label="Browse...")
        self.btn_browse.Bind(wx.EVT_BUTTON, self._on_browse_sqlite)
        db_row.Add(self.db_ctrl, 1, wx.RIGHT, 6)
        db_row.Add(self.btn_browse, 0)

        self.user_lbl = wx.StaticText(self, label="Username:")
        self.user_ctrl = wx.TextCtrl(self, value=existing.username or "" if existing else "")

        self.pwd_lbl = wx.StaticText(self, label="Password / URI:")
        self.pwd_ctrl = wx.TextCtrl(self, style=wx.TE_PASSWORD)
        self.pwd_ctrl.SetHint("Leave blank to keep existing" if existing else "")

        self.wh_lbl = wx.StaticText(self, label="Warehouse (Snowflake):")
        self.wh_ctrl = wx.TextCtrl(self, value=existing.warehouse or "" if existing else "")

        self.role_lbl = wx.StaticText(self, label="Role (Snowflake):")
        self.role_ctrl = wx.TextCtrl(self, value=existing.role or "" if existing else "")

        self.auth_lbl = wx.StaticText(self, label="Authenticator:")
        self.auth_ctrl = wx.ComboBox(
            self,
            value=existing.authenticator or "" if existing else "",
            choices=["externalbrowser", "snowflake", "snowflake_jwt"],
            style=wx.CB_DROPDOWN,
        )
        self.auth_ctrl.SetHint("externalbrowser or https://org.okta.com")

        self.keep_alive_chk = wx.CheckBox(
            self,
            label="Keep session alive & notify me when expired (Okta SSO)",
        )
        self.keep_alive_chk.SetValue(existing.keep_alive if existing else True)

        rows = [
            (wx.StaticText(self, label="Connection Name:"), self.name_ctrl),
            (wx.StaticText(self, label="Database Type:"), self.type_choice),
            (self.host_lbl, self.host_ctrl),
            (self.port_lbl, self.port_ctrl),
            (self.db_lbl, db_row),
            (self.user_lbl, self.user_ctrl),
            (self.pwd_lbl, self.pwd_ctrl),
            (self.wh_lbl, self.wh_ctrl),
            (self.role_lbl, self.role_ctrl),
            (self.auth_lbl, self.auth_ctrl),
        ]
        for lbl, ctrl in rows:
            grid.Add(lbl, 0, wx.ALIGN_CENTER_VERTICAL)
            grid.Add(ctrl, 1, wx.EXPAND)

        root.Add(grid, 1, wx.EXPAND | wx.ALL, 14)
        root.Add(self.keep_alive_chk, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 14)

        btn_sizer = wx.StdDialogButtonSizer()
        ok_btn = wx.Button(self, wx.ID_OK, label="Save")
        cancel_btn = wx.Button(self, wx.ID_CANCEL)
        btn_sizer.AddButton(ok_btn)
        btn_sizer.AddButton(cancel_btn)
        btn_sizer.Realize()
        ok_btn.Bind(wx.EVT_BUTTON, self._on_save)
        root.Add(btn_sizer, 0, wx.ALL | wx.ALIGN_RIGHT, 12)

        self.type_choice.Bind(wx.EVT_CHOICE, lambda _e: self._sync_fields())
        self.SetSizer(root)
        self._sync_fields()
        self.CentreOnParent()

    def _selected_db_type(self) -> DatabaseType:
        return self._db_types[self.type_choice.GetSelection()]

    def _sync_fields(self) -> None:
        dt = self._selected_db_type()
        is_sqlite = dt == DatabaseType.SQLITE
        is_sf = dt == DatabaseType.SNOWFLAKE
        is_mongo = dt == DatabaseType.MONGODB

        self.host_lbl.SetLabel("Snowflake Account:" if is_sf else "Host:")
        self.host_lbl.Show(not is_sqlite)
        self.host_ctrl.Show(not is_sqlite)

        self.port_lbl.Show(not is_sqlite and not is_sf)
        self.port_ctrl.Show(not is_sqlite and not is_sf)
        if not self.existing and not self.port_ctrl.GetValue() and dt.default_port:
            self.port_ctrl.SetHint(str(dt.default_port))

        self.db_lbl.SetLabel("SQLite File or Folder:" if is_sqlite else "Default Database:")
        self.btn_browse.Show(is_sqlite)

        self.user_lbl.Show(not is_sqlite)
        self.user_ctrl.Show(not is_sqlite)
        self.pwd_lbl.SetLabel("MongoDB URI or Password:" if is_mongo else "Password:")
        self.pwd_lbl.Show(not is_sqlite)
        self.pwd_ctrl.Show(not is_sqlite)

        for w in (
            self.wh_lbl,
            self.wh_ctrl,
            self.role_lbl,
            self.role_ctrl,
            self.auth_lbl,
            self.auth_ctrl,
        ):
            w.Show(is_sf)

        self.Layout()

    def _on_browse_sqlite(self, _evt: wx.CommandEvent) -> None:
        with wx.FileDialog(
            self,
            "Select SQLite Database File",
            wildcard=(
                "SQLite files (*.db;*.sqlite;*.sqlite3)|*.db;*.sqlite;*.sqlite3|All files (*.*)|*.*"
            ),
            style=wx.FD_OPEN,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.db_ctrl.SetValue(dlg.GetPath())

    def _on_save(self, _evt: wx.CommandEvent) -> None:
        if not self.name_ctrl.GetValue().strip():
            wx.MessageBox(
                "Connection name is required.", "Validation", wx.OK | wx.ICON_WARNING, self
            )
            return
        self.EndModal(wx.ID_OK)

    def build_result(self) -> tuple[ConnectionConfig, ConnectionSecret]:
        """Build ConnectionConfig and ConnectionSecret from form inputs."""
        dt = self._selected_db_type()
        port_txt = self.port_ctrl.GetValue().strip()
        port = int(port_txt) if port_txt.isdigit() else dt.default_port
        host_val = self.host_ctrl.GetValue().strip() or None
        pwd_val = self.pwd_ctrl.GetValue() or None

        is_mongo_uri = dt == DatabaseType.MONGODB and pwd_val and pwd_val.startswith("mongodb")
        cfg = ConnectionConfig(
            id=self.existing.id if self.existing else ConnectionConfig(name="tmp", db_type=dt).id,
            name=self.name_ctrl.GetValue().strip(),
            db_type=dt,
            host=None if (dt == DatabaseType.SNOWFLAKE or dt == DatabaseType.SQLITE) else host_val,
            port=None if (dt == DatabaseType.SNOWFLAKE or dt == DatabaseType.SQLITE) else port,
            account=host_val if dt == DatabaseType.SNOWFLAKE else None,
            warehouse=self.wh_ctrl.GetValue().strip() or None
            if dt == DatabaseType.SNOWFLAKE
            else None,
            role=self.role_ctrl.GetValue().strip() or None
            if dt == DatabaseType.SNOWFLAKE
            else None,
            authenticator=self.auth_ctrl.GetValue().strip() or None
            if dt == DatabaseType.SNOWFLAKE
            else None,
            username=self.user_ctrl.GetValue().strip() or None
            if dt != DatabaseType.SQLITE
            else None,
            database=self.db_ctrl.GetValue().strip() or None,
            keep_alive=self.keep_alive_chk.GetValue(),
            auto_renew_prompt=self.keep_alive_chk.GetValue(),
            has_secret=self.existing.has_secret if self.existing else False,
            secret_ref=self.existing.secret_ref if self.existing else None,
        )
        secret = ConnectionSecret(
            password=None if is_mongo_uri else pwd_val,
            uri=pwd_val if is_mongo_uri else None,
        )
        return cfg, secret


class ConnectionsDialog(wx.Dialog):
    """Dialog to add, edit, delete, test, and import user database connections."""

    def __init__(self, parent: wx.Window | None, engine: WardenEngine) -> None:
        super().__init__(
            parent,
            title="WardenDB — Manage Database Connections",
            size=(720, 440),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.SetIcon(make_app_icon())
        self.engine = engine
        self._connections: list[ConnectionConfig] = []

        root = wx.BoxSizer(wx.VERTICAL)

        self.list_ctrl = wx.ListCtrl(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SUNKEN)
        self.list_ctrl.InsertColumn(0, "Name", width=130)
        self.list_ctrl.InsertColumn(1, "Type", width=100)
        self.list_ctrl.InsertColumn(2, "Status", width=95)
        self.list_ctrl.InsertColumn(3, "Host / Account", width=170)
        self.list_ctrl.InsertColumn(4, "Database / Path", width=190)
        root.Add(self.list_ctrl, 1, wx.EXPAND | wx.ALL, 12)

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        for label, handler in (
            ("Add...", self._on_add),
            ("Edit...", self._on_edit),
            ("Delete", self._on_delete),
            ("Test Connection", self._on_test),
            ("Renew / Re-auth", self._on_renew),
            ("Import Local Configs", self._on_import),
            ("Add Demo SQLite", self._on_demo_sqlite),
        ):
            btn = wx.Button(self, label=label)
            btn.Bind(wx.EVT_BUTTON, handler)
            btn_row.Add(btn, 0, wx.RIGHT, 6)

        root.Add(btn_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        close_btn = wx.Button(self, wx.ID_CLOSE, label="Close")
        close_btn.Bind(wx.EVT_BUTTON, lambda _e: self.EndModal(wx.ID_OK))
        root.Add(close_btn, 0, wx.ALL | wx.ALIGN_RIGHT, 12)

        self.SetSizer(root)
        self.CentreOnScreen()
        self.refresh_list()

    def refresh_list(self) -> None:
        """Reload connections from ConnectionStore."""
        self.list_ctrl.DeleteAllItems()
        self._connections = self.engine.store.list_connections()
        health_map = {h.connection_id: h.status for h in self.engine.get_connection_health()}
        for conn in self._connections:
            idx = self.list_ctrl.InsertItem(self.list_ctrl.GetItemCount(), conn.name)
            self.list_ctrl.SetItem(idx, 1, conn.db_type.display_name)
            self.list_ctrl.SetItem(idx, 2, health_map.get(conn.id, "idle"))
            self.list_ctrl.SetItem(idx, 3, conn.account or conn.host or "-")
            self.list_ctrl.SetItem(idx, 4, conn.database or "-")

    def _selected_conn(self) -> ConnectionConfig | None:
        idx = self.list_ctrl.GetFirstSelected()
        if 0 <= idx < len(self._connections):
            return self._connections[idx]
        return None

    def _on_add(self, _evt: wx.CommandEvent) -> None:
        dlg = ConnectionEditDialog(self)
        try:
            if dlg.ShowModal() == wx.ID_OK:
                cfg, secret = dlg.build_result()
                self.engine.store.upsert(cfg, secret)
                self.refresh_list()
        except ValueError as exc:
            wx.MessageBox(str(exc), "Error", wx.OK | wx.ICON_ERROR, self)
        finally:
            dlg.Destroy()

    def _on_edit(self, _evt: wx.CommandEvent) -> None:
        conn = self._selected_conn()
        if not conn:
            return
        dlg = ConnectionEditDialog(self, existing=conn)
        try:
            if dlg.ShowModal() == wx.ID_OK:
                cfg, secret = dlg.build_result()
                self.engine.store.upsert(cfg, secret)
                self.refresh_list()
        except ValueError as exc:
            wx.MessageBox(str(exc), "Error", wx.OK | wx.ICON_ERROR, self)
        finally:
            dlg.Destroy()

    def _on_delete(self, _evt: wx.CommandEvent) -> None:
        conn = self._selected_conn()
        if not conn:
            return
        if (
            wx.MessageBox(
                f"Delete connection '{conn.name}'?",
                "Confirm Delete",
                wx.YES_NO | wx.ICON_QUESTION,
                self,
            )
            == wx.YES
        ):
            self.engine.store.delete(conn.id)
            self.refresh_list()

    def _on_test(self, _evt: wx.CommandEvent) -> None:
        conn = self._selected_conn()
        if not conn:
            return

        def _worker() -> None:
            import anyio

            ok, msg = anyio.run(self.engine.test_connection, conn.id)

            def _show() -> None:
                if self:
                    self.refresh_list()
                    wx.MessageBox(
                        msg,
                        "Connection Test",
                        wx.OK | (wx.ICON_INFORMATION if ok else wx.ICON_ERROR),
                        self,
                    )

            wx.CallAfter(_show)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_renew(self, _evt: wx.CommandEvent) -> None:
        conn = self._selected_conn()
        if not conn:
            return

        def _worker() -> None:
            import anyio

            ok, msg = anyio.run(self.engine.renew_connection, conn.id)

            def _show() -> None:
                if self:
                    self.refresh_list()
                    wx.MessageBox(
                        msg,
                        "Session Renewal",
                        wx.OK | (wx.ICON_INFORMATION if ok else wx.ICON_ERROR),
                        self,
                    )

            wx.CallAfter(_show)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_import(self, _evt: wx.CommandEvent) -> None:
        discovered = discover_local_imports()
        count = 0
        for entries in discovered.values():
            for cfg, secret in entries:
                if self.engine.store.get_by_name(cfg.name) is None:
                    self.engine.store.upsert(cfg, secret)
                    count += 1
        self.refresh_list()
        wx.MessageBox(
            f"Imported {count} new connection(s) from local config files.",
            "Local Config Import",
            wx.OK | wx.ICON_INFORMATION,
            self,
        )

    def _on_demo_sqlite(self, _evt: wx.CommandEvent) -> None:
        self.engine.store.create_demo_sqlite_connection()
        self.refresh_list()
