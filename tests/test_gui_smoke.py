"""Smoke tests for wxPython tray icon, approval dialogs, monitor, and management UI."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

wx = pytest.importorskip("wx")

from wardendb.config import AppConfig  # noqa: E402
from wardendb.core.engine import WardenEngine  # noqa: E402
from wardendb.core.store import ConnectionStore  # noqa: E402
from wardendb.gui.about_dialog import AboutDialog  # noqa: E402
from wardendb.gui.approval_dialog import AccessRequestDialog, LimitedPermissionsDialog  # noqa: E402
from wardendb.gui.connections_dialog import ConnectionsDialog  # noqa: E402
from wardendb.gui.icons import make_app_icon, make_tray_icon  # noqa: E402
from wardendb.gui.monitor_frame import ActivityMonitorFrame  # noqa: E402
from wardendb.gui.renewal_dialog import SessionExpiredDialog  # noqa: E402
from wardendb.gui.sessions_dialog import SessionsDialog  # noqa: E402
from wardendb.gui.tray import WardenDBTaskBarIcon, format_tray_tooltip  # noqa: E402
from wardendb.models import (  # noqa: E402
    AccessLevel,
    AccessRequest,
    ActivityEvent,
    ApprovalDecision,
    ConnectionConfig,
    DatabaseType,
    Permission,
)
from wardendb.security.credentials import CredentialStore  # noqa: E402

pytestmark = pytest.mark.skipif(
    sys.platform.startswith("linux")
    and not os.environ.get("DISPLAY")
    and not os.environ.get("WAYLAND_DISPLAY"),
    reason="No display server available on headless Linux",
)


def test_gui_components_smoke(tmp_path: Path) -> None:
    app = wx.App(False)
    try:
        cfg = AppConfig(config_dir=tmp_path)
        store = ConnectionStore(
            tmp_path, credential_store=CredentialStore(tmp_path, force_file_backend=True)
        )
        sf_conn = store.upsert(
            ConnectionConfig(
                name="xyz",
                db_type=DatabaseType.SNOWFLAKE,
                account="acct",
                username="owner",
            )
        )
        engine = WardenEngine(config=cfg, store=store)

        # Icons
        for state in ("idle", "active", "pending", "expired"):
            assert make_tray_icon(state).IsOk()
        assert make_app_icon().IsOk()

        # Tray tooltip formatting
        tooltip_idle, st_idle = format_tray_tooltip(engine)
        assert st_idle == "idle"
        assert "Idle" in tooltip_idle

        req, _fut = engine.access_manager.request_approval(
            agent_name="Gemini",
            connection=sf_conn,
            available_databases=["ANALYTICS", "FINANCE"],
            reason="Need to read quarterly revenue",
        )
        tooltip_pending, st_pending = format_tray_tooltip(engine)
        assert st_pending == "pending"
        assert "Gemini" in tooltip_pending

        engine.access_manager.resolve_approval(
            req.request_id,
            ApprovalDecision(
                access_level=AccessLevel.LIMITED,
                allowed_databases=["ANALYTICS"],
                allowed_permissions=[Permission.SELECT],
            ),
        )
        tooltip_active, st_active = format_tray_tooltip(engine)
        assert st_active == "active"
        assert tooltip_active == "Gemini / Snowflake xyz"

        # TaskBarIcon creation & cleanup
        tray = WardenDBTaskBarIcon(
            engine=engine,
            on_open_monitor=lambda: None,
            on_open_connections=lambda: None,
            on_open_sessions=lambda: None,
            on_quit=lambda: None,
            on_open_about=lambda: None,
        )
        menu = tray.CreatePopupMenu()
        assert menu.GetMenuItemCount() >= 7
        menu.Destroy()
        tray.RemoveIcon()
        tray.Destroy()

        about_dlg = AboutDialog(None)
        about_dlg.Destroy()

        # Monitor frame
        monitor = ActivityMonitorFrame(
            engine=engine,
            on_open_connections=lambda: None,
            on_open_sessions=lambda: None,
            hide_on_close=False,
        )
        monitor.append_event(
            ActivityEvent(
                agent_name="Gemini",
                connection_name="xyz",
                db_type=DatabaseType.SNOWFLAKE,
                database="ANALYTICS",
                action="query",
                request_payload="SELECT 1",
                response_payload='{"rows": [[1]]}',
                status="ok",
                duration_ms=4.2,
            )
        )
        assert monitor.list_ctrl.GetItemCount() >= 1
        monitor.Destroy()

        # Approval & LimitedPermissions dialogs
        sample_req = AccessRequest(
            agent_name="Gemini",
            connection_id=sf_conn.id,
            connection_name="xyz",
            db_type=DatabaseType.SNOWFLAKE,
            available_databases=["ANALYTICS", "FINANCE"],
        )
        req_dlg = AccessRequestDialog(None, engine, sample_req)
        req_dlg.Destroy()

        lim_dlg = LimitedPermissionsDialog(
            parent=None,
            engine=engine,
            connection_id=sf_conn.id,
            connection_name="xyz",
            db_type=DatabaseType.SNOWFLAKE,
            agent_name="Gemini",
            initial_databases=["ANALYTICS", "FINANCE"],
        )
        assert lim_dlg.get_selected_databases() == ["ANALYTICS", "FINANCE"]
        assert Permission.SELECT in lim_dlg.get_selected_permissions()
        lim_dlg.Destroy()

        # Connections & Sessions dialogs
        conns_dlg = ConnectionsDialog(None, engine)
        assert conns_dlg.list_ctrl.GetItemCount() == 1
        conns_dlg.Destroy()

        sess_dlg = SessionsDialog(None, engine)
        assert sess_dlg.list_ctrl.GetItemCount() == 1
        sess_dlg.Destroy()

        # Expired session state, tray item, and renewal dialog
        engine.health_manager.mark_expired(
            sf_conn, "Authentication token has expired", waiting_agent="Gemini"
        )
        tooltip_exp, st_exp = format_tray_tooltip(engine)
        assert st_exp == "expired"
        assert "expired" in tooltip_exp.lower()

        tray_exp = WardenDBTaskBarIcon(
            engine=engine,
            on_open_monitor=lambda: None,
            on_open_connections=lambda: None,
            on_open_sessions=lambda: None,
            on_quit=lambda: None,
            on_renew_connection=lambda _cid: None,
        )
        menu_exp = tray_exp.CreatePopupMenu()
        labels = [
            menu_exp.FindItemByPosition(i).GetItemLabelText()
            for i in range(menu_exp.GetMenuItemCount())
        ]
        assert any("Renew Expired Connection" in lbl for lbl in labels)
        menu_exp.Destroy()
        tray_exp.RemoveIcon()
        tray_exp.Destroy()

        ren_dlg = SessionExpiredDialog(None, engine, engine.health_manager.get(sf_conn))
        ren_dlg.Destroy()
    finally:
        app.Destroy()
