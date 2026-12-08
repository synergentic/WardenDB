"""Approval prompt and granular per-database/per-operation permission dialogs."""

from __future__ import annotations

import threading

import wx

from wardendb.core.engine import WardenEngine
from wardendb.gui.icons import make_app_icon
from wardendb.models import AccessLevel, AccessRequest, ApprovalDecision, DatabaseType, Permission
from wardendb.security.policy import (
    get_permissions_for_db_type,
    get_readonly_permissions,
    get_readwrite_permissions,
)


class LimitedPermissionsDialog(wx.Dialog):
    """Dialog allowing the owner to select allowed databases and DB-specific permissions."""

    def __init__(
        self,
        parent: wx.Window | None,
        engine: WardenEngine,
        connection_id: str,
        connection_name: str,
        db_type: DatabaseType,
        agent_name: str,
        initial_databases: list[str] | None = None,
        selected_databases: list[str] | None = None,
        selected_permissions: list[Permission] | None = None,
    ) -> None:
        super().__init__(
            parent,
            title=f"Limited Access — {agent_name} on {db_type.display_name} ({connection_name})",
            size=(740, 520),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.STAY_ON_TOP,
        )
        self.SetIcon(make_app_icon())
        self.engine = engine
        self.connection_id = connection_id
        self.db_type = db_type
        self._selected_dbs_pre = set(selected_databases or [])
        self._perm_checkboxes: dict[Permission, wx.CheckBox] = {}
        self._db_names: list[str] = list(initial_databases or [])

        root = wx.BoxSizer(wx.VERTICAL)

        header = wx.StaticText(
            self,
            label=(
                f"Choose which {db_type.display_name} databases and operations "
                f"agent '{agent_name}' may use on '{connection_name}':"
            ),
        )
        header.Wrap(700)
        root.Add(header, 0, wx.ALL | wx.EXPAND, 12)

        split_sizer = wx.BoxSizer(wx.HORIZONTAL)

        # Left column: Accessible Databases
        db_box = wx.StaticBoxSizer(wx.VERTICAL, self, "Accessible Databases")
        self.db_status_lbl = wx.StaticText(self, label="Select databases:")
        db_box.Add(self.db_status_lbl, 0, wx.ALL, 4)

        self.db_checklist = wx.CheckListBox(self, choices=self._db_names)
        for idx, name in enumerate(self._db_names):
            if not self._selected_dbs_pre or name in self._selected_dbs_pre:
                self.db_checklist.Check(idx, True)
        db_box.Add(self.db_checklist, 1, wx.EXPAND | wx.ALL, 4)

        db_btn_row = wx.BoxSizer(wx.HORIZONTAL)
        btn_db_all = wx.Button(self, label="All DBs")
        btn_db_none = wx.Button(self, label="None")
        btn_db_all.Bind(wx.EVT_BUTTON, lambda _e: self._check_all_dbs(True))
        btn_db_none.Bind(wx.EVT_BUTTON, lambda _e: self._check_all_dbs(False))
        db_btn_row.Add(btn_db_all, 0, wx.RIGHT, 6)
        db_btn_row.Add(btn_db_none, 0)
        db_box.Add(db_btn_row, 0, wx.ALL, 4)

        custom_row = wx.BoxSizer(wx.HORIZONTAL)
        self.custom_db_input = wx.TextCtrl(self)
        self.custom_db_input.SetHint("Add database name...")
        btn_add_db = wx.Button(self, label="Add")
        btn_add_db.Bind(wx.EVT_BUTTON, self._on_add_custom_db)
        custom_row.Add(self.custom_db_input, 1, wx.RIGHT, 6)
        custom_row.Add(btn_add_db, 0)
        db_box.Add(custom_row, 0, wx.EXPAND | wx.ALL, 4)

        split_sizer.Add(db_box, 1, wx.EXPAND | wx.RIGHT, 10)

        # Right column: Permissions tailored to db_type
        perm_box = wx.StaticBoxSizer(wx.VERTICAL, self, f"{db_type.display_name} Permissions")

        preset_row = wx.BoxSizer(wx.HORIZONTAL)
        btn_ro = wx.Button(self, label="Read-Only")
        btn_rw = wx.Button(self, label="Read + Write")
        btn_all = wx.Button(self, label="Select All")
        btn_clear = wx.Button(self, label="Clear")
        btn_ro.Bind(
            wx.EVT_BUTTON, lambda _e: self._apply_preset(get_readonly_permissions(self.db_type))
        )
        btn_rw.Bind(
            wx.EVT_BUTTON, lambda _e: self._apply_preset(get_readwrite_permissions(self.db_type))
        )
        btn_all.Bind(wx.EVT_BUTTON, lambda _e: self._set_all_perms(True))
        btn_clear.Bind(wx.EVT_BUTTON, lambda _e: self._set_all_perms(False))
        for b in (btn_ro, btn_rw, btn_all, btn_clear):
            preset_row.Add(b, 0, wx.RIGHT, 5)
        perm_box.Add(preset_row, 0, wx.ALL, 4)

        scroll = wx.ScrolledWindow(self, style=wx.VSCROLL)
        scroll.SetScrollRate(0, 12)
        scroll_sizer = wx.BoxSizer(wx.VERTICAL)

        default_selected = (
            set(selected_permissions)
            if selected_permissions is not None
            else set(get_readonly_permissions(db_type))
        )

        grouped: dict[str, list] = {}
        for meta in get_permissions_for_db_type(db_type):
            grouped.setdefault(meta.category, []).append(meta)

        for category, items in grouped.items():
            cat_box = wx.StaticBoxSizer(wx.VERTICAL, scroll, category)
            grid = wx.FlexGridSizer(cols=2, vgap=4, hgap=12)
            for meta in items:
                chk = wx.CheckBox(scroll, label=meta.label)
                chk.SetToolTip(meta.description)
                chk.SetValue(meta.code in default_selected)
                self._perm_checkboxes[meta.code] = chk
                grid.Add(chk, 0, wx.ALIGN_CENTER_VERTICAL)
            cat_box.Add(grid, 0, wx.EXPAND | wx.ALL, 4)
            scroll_sizer.Add(cat_box, 0, wx.EXPAND | wx.BOTTOM, 8)

        scroll.SetSizer(scroll_sizer)
        perm_box.Add(scroll, 1, wx.EXPAND | wx.ALL, 4)
        split_sizer.Add(perm_box, 2, wx.EXPAND)

        root.Add(split_sizer, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)

        btn_sizer = wx.StdDialogButtonSizer()
        ok_btn = wx.Button(self, wx.ID_OK, label="Grant Limited Access")
        cancel_btn = wx.Button(self, wx.ID_CANCEL)
        btn_sizer.AddButton(ok_btn)
        btn_sizer.AddButton(cancel_btn)
        btn_sizer.Realize()
        ok_btn.Bind(wx.EVT_BUTTON, self._on_confirm)
        root.Add(btn_sizer, 0, wx.ALL | wx.ALIGN_RIGHT, 12)

        self.SetSizer(root)
        self.CentreOnScreen()

        if not self._db_names:
            self._load_databases_async()

    def _load_databases_async(self) -> None:
        self.db_status_lbl.SetLabel("Loading databases from server...")

        def _worker() -> None:
            import anyio

            try:
                dbs = anyio.run(self.engine.fetch_connection_databases, self.connection_id)
            except Exception:
                dbs = []

            def _apply() -> None:
                if not self:
                    return
                if dbs:
                    for db in dbs:
                        if db not in self._db_names:
                            self._db_names.append(db)
                            idx = self.db_checklist.Append(db)
                            if not self._selected_dbs_pre or db in self._selected_dbs_pre:
                                self.db_checklist.Check(idx, True)
                    self.db_status_lbl.SetLabel(f"Found {len(self._db_names)} database(s):")
                else:
                    self.db_status_lbl.SetLabel("No databases returned; add one below:")

            wx.CallAfter(_apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _check_all_dbs(self, checked: bool) -> None:
        for i in range(self.db_checklist.GetCount()):
            self.db_checklist.Check(i, checked)

    def _on_add_custom_db(self, _evt: wx.CommandEvent) -> None:
        val = self.custom_db_input.GetValue().strip()
        if not val:
            return
        if val not in self._db_names:
            self._db_names.append(val)
            idx = self.db_checklist.Append(val)
            self.db_checklist.Check(idx, True)
        self.custom_db_input.SetValue("")

    def _apply_preset(self, perms: list[Permission]) -> None:
        target = set(perms)
        for code, chk in self._perm_checkboxes.items():
            chk.SetValue(code in target)

    def _set_all_perms(self, checked: bool) -> None:
        for chk in self._perm_checkboxes.values():
            chk.SetValue(checked)

    def _on_confirm(self, _evt: wx.CommandEvent) -> None:
        if not self.get_selected_databases():
            wx.MessageBox(
                "Please select at least one database.",
                "Validation",
                wx.OK | wx.ICON_WARNING,
                parent=self,
            )
            return
        if not self.get_selected_permissions():
            wx.MessageBox(
                "Please select at least one permission.",
                "Validation",
                wx.OK | wx.ICON_WARNING,
                parent=self,
            )
            return
        self.EndModal(wx.ID_OK)

    def get_selected_databases(self) -> list[str]:
        """Return checked database names."""
        return [
            self.db_checklist.GetString(i)
            for i in range(self.db_checklist.GetCount())
            if self.db_checklist.IsChecked(i)
        ]

    def get_selected_permissions(self) -> list[Permission]:
        """Return checked Permission values."""
        return [code for code, chk in self._perm_checkboxes.items() if chk.GetValue()]


class AccessRequestDialog(wx.Dialog):
    """Popup asking the owner to Allow All, Allow Limited, or Deny an agent request."""

    def __init__(
        self,
        parent: wx.Window | None,
        engine: WardenEngine,
        request: AccessRequest,
    ) -> None:
        super().__init__(
            parent,
            title="WardenDB — Database Access Request",
            size=(520, 250),
            style=wx.DEFAULT_DIALOG_STYLE | wx.STAY_ON_TOP,
        )
        self.SetIcon(make_app_icon())
        self.engine = engine
        self.request = request
        self.decision = ApprovalDecision(access_level=AccessLevel.DENIED)

        root = wx.BoxSizer(wx.VERTICAL)

        msg = (
            f"Agent {request.agent_name} would like to access your connection "
            f"to the {request.db_type.display_name} database through the "
            f"{request.connection_name} connection."
        )
        prompt_lbl = wx.StaticText(self, label=msg)
        font = prompt_lbl.GetFont()
        font.SetPointSize(font.GetPointSize() + 1)
        font.MakeBold()
        prompt_lbl.SetFont(font)
        prompt_lbl.Wrap(480)
        root.Add(prompt_lbl, 0, wx.ALL | wx.EXPAND, 16)

        if request.reason:
            reason_lbl = wx.StaticText(self, label=f"Reason: {request.reason}")
            reason_lbl.Wrap(480)
            root.Add(reason_lbl, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 16)

        root.AddStretchSpacer()

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        btn_allow_all = wx.Button(self, label="Allow All")
        btn_allow_limited = wx.Button(self, label="Allow Limited...")
        btn_deny = wx.Button(self, label="Deny")

        btn_allow_all.Bind(wx.EVT_BUTTON, self._on_allow_all)
        btn_allow_limited.Bind(wx.EVT_BUTTON, self._on_allow_limited)
        btn_deny.Bind(wx.EVT_BUTTON, self._on_deny)

        btn_row.Add(btn_allow_all, 0, wx.RIGHT, 8)
        btn_row.Add(btn_allow_limited, 0, wx.RIGHT, 8)
        btn_row.Add(btn_deny, 0)

        root.Add(btn_row, 0, wx.ALL | wx.ALIGN_RIGHT, 16)
        self.SetSizer(root)
        self.CentreOnScreen()

    def _on_allow_all(self, _evt: wx.CommandEvent) -> None:
        self.decision = ApprovalDecision(access_level=AccessLevel.ALL)
        self.EndModal(wx.ID_OK)

    def _on_allow_limited(self, _evt: wx.CommandEvent) -> None:
        dlg = LimitedPermissionsDialog(
            parent=self,
            engine=self.engine,
            connection_id=self.request.connection_id,
            connection_name=self.request.connection_name,
            db_type=self.request.db_type,
            agent_name=self.request.agent_name,
            initial_databases=self.request.available_databases,
        )
        try:
            if dlg.ShowModal() == wx.ID_OK:
                self.decision = ApprovalDecision(
                    access_level=AccessLevel.LIMITED,
                    allowed_databases=dlg.get_selected_databases(),
                    allowed_permissions=dlg.get_selected_permissions(),
                )
                self.EndModal(wx.ID_OK)
        finally:
            dlg.Destroy()

    def _on_deny(self, _evt: wx.CommandEvent) -> None:
        self.decision = ApprovalDecision(access_level=AccessLevel.DENIED)
        self.EndModal(wx.ID_CANCEL)
