"""Programmatic tray and window icons for WardenDB across Windows, macOS, and Linux."""

from __future__ import annotations

import sys
from typing import Literal

import wx

TrayState = Literal["idle", "active", "pending", "expired"]

_STATE_DOT_COLORS: dict[TrayState, tuple[int, int, int]] = {
    "idle": (96, 165, 250),  # calm blue
    "active": (34, 197, 94),  # active green
    "pending": (245, 158, 11),  # amber alert
    "expired": (239, 68, 68),  # red expired warning
}


def make_tray_bitmap(state: TrayState = "idle", size: int | None = None) -> wx.Bitmap:
    """Draw a clean database cylinder icon with a status indicator dot."""
    px = size or (22 if sys.platform == "darwin" else 32)
    bmp = wx.Bitmap(px, px, 32)
    bmp.UseAlpha()

    dc = wx.MemoryDC(bmp)
    dc.SetBackground(wx.Brush(wx.Colour(0, 0, 0, 0)))
    dc.Clear()

    gc = wx.GraphicsContext.Create(dc)
    if gc is not None:
        s = float(px)
        body_color = wx.Colour(59, 130, 246) if state != "pending" else wx.Colour(217, 119, 6)
        rim_color = wx.Colour(147, 197, 253)
        outline = wx.Colour(30, 58, 138)

        left = s * 0.14
        width = s * 0.68
        top = s * 0.16
        height = s * 0.66
        ellipse_h = s * 0.22

        # Cylinder body
        gc.SetBrush(wx.Brush(body_color))
        gc.SetPen(wx.Pen(outline, max(1, round(s * 0.05))))
        gc.DrawRoundedRectangle(
            left, top + ellipse_h * 0.45, width, height - ellipse_h * 0.45, s * 0.08
        )

        # Horizontal bands
        gc.SetPen(wx.Pen(wx.Colour(219, 234, 254, 180), max(1, round(s * 0.04))))
        gc.StrokeLine(
            left + s * 0.04, top + height * 0.48, left + width - s * 0.04, top + height * 0.48
        )
        gc.StrokeLine(
            left + s * 0.04, top + height * 0.72, left + width - s * 0.04, top + height * 0.72
        )

        # Top cap
        gc.SetBrush(wx.Brush(rim_color))
        gc.SetPen(wx.Pen(outline, max(1, round(s * 0.05))))
        gc.DrawEllipse(left, top, width, ellipse_h)

        # Status dot at bottom-right
        r, g, b = _STATE_DOT_COLORS[state]
        dot_d = s * 0.34
        dot_x = s - dot_d - s * 0.04
        dot_y = s - dot_d - s * 0.04
        gc.SetBrush(wx.Brush(wx.Colour(r, g, b)))
        gc.SetPen(wx.Pen(wx.Colour(15, 23, 42), max(1, round(s * 0.06))))
        gc.DrawEllipse(dot_x, dot_y, dot_d, dot_d)

    dc.SelectObject(wx.NullBitmap)
    return bmp


def make_tray_icon(state: TrayState = "idle") -> wx.Icon:
    """Create a wx.Icon for the system tray / menu bar."""
    icon = wx.Icon()
    icon.CopyFromBitmap(make_tray_bitmap(state))
    return icon


def make_app_icon() -> wx.Icon:
    """Create a larger wx.Icon for frames and dialogs."""
    icon = wx.Icon()
    icon.CopyFromBitmap(make_tray_bitmap("active", size=48))
    return icon
