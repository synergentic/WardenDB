"""About WardenDB dialog displaying version, channel, commit, and runtime environment."""

from __future__ import annotations

import platform

import wx

from wardendb import get_version_info
from wardendb.gui.icons import make_app_icon


class AboutDialog(wx.Dialog):
    """Modal dialog showing version, branch/channel, commit SHA, and environment."""

    def __init__(self, parent: wx.Window | None = None) -> None:
        super().__init__(
            parent,
            title="About WardenDB",
            size=(440, 320),
            style=wx.DEFAULT_DIALOG_STYLE,
        )
        self.SetIcon(make_app_icon())
        info = get_version_info()

        root = wx.BoxSizer(wx.VERTICAL)

        title_lbl = wx.StaticText(self, label=f"WardenDB {info.display}")
        title_font = title_lbl.GetFont()
        title_font.SetPointSize(title_font.GetPointSize() + 3)
        title_font.MakeBold()
        title_lbl.SetFont(title_font)
        root.Add(title_lbl, 0, wx.ALL, 14)

        grid = wx.FlexGridSizer(cols=2, vgap=6, hgap=12)
        rows = [
            ("Display Version:", info.display),
            ("PEP 440 Version:", info.pep440),
            ("Release Channel:", info.channel),
            ("Git Branch:", info.branch or "unknown"),
            ("Commit ID:", info.commit or "unknown"),
            ("Working Tree:", "dirty (uncommitted changes)" if info.dirty else "clean"),
            ("Python:", platform.python_version()),
            ("wxPython:", wx.__version__),
        ]
        for key, val in rows:
            k_lbl = wx.StaticText(self, label=key)
            k_font = k_lbl.GetFont()
            k_font.MakeBold()
            k_lbl.SetFont(k_font)
            v_lbl = wx.StaticText(self, label=val)
            grid.Add(k_lbl, 0, wx.ALIGN_CENTER_VERTICAL)
            grid.Add(v_lbl, 0, wx.ALIGN_CENTER_VERTICAL)

        root.Add(grid, 1, wx.LEFT | wx.RIGHT | wx.EXPAND, 16)

        close_btn = wx.Button(self, wx.ID_OK, label="Close")
        root.Add(close_btn, 0, wx.ALL | wx.ALIGN_RIGHT, 14)

        self.SetSizer(root)
        self.CentreOnScreen()
