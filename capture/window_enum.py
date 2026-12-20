from __future__ import annotations

import platform
from typing import Dict, List, Optional


def list_windows() -> List[Dict[str, int | str]]:
    """Return visible windows as title + geometry. Best effort across OSes."""
    try:
        import pygetwindow as gw

        windows = []
        for win in gw.getAllWindows():
            try:
                if win.title and not win.isMinimized and win.width > 20 and win.height > 20:
                    windows.append(
                        {
                            "title": win.title,
                            "left": int(win.left),
                            "top": int(win.top),
                            "width": int(win.width),
                            "height": int(win.height),
                        }
                    )
            except Exception:
                continue
        return windows
    except Exception:
        pass

    if platform.system() == "Windows":
        try:
            import win32gui

            windows: List[Dict[str, int | str]] = []

            def _enum(hwnd, _):
                if not win32gui.IsWindowVisible(hwnd):
                    return
                title = win32gui.GetWindowText(hwnd)
                left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                width, height = right - left, bottom - top
                if title and width > 20 and height > 20:
                    windows.append(
                        {"title": title, "left": left, "top": top, "width": width, "height": height}
                    )

            win32gui.EnumWindows(_enum, None)
            return windows
        except Exception:
            return []

    return []


def get_window_rect_under_cursor() -> Optional[Dict[str, int]]:
    """Return geometry of the window currently under the cursor on Windows."""
    if platform.system() != "Windows":
        return None
    try:
        import win32api
        import win32gui

        point = win32api.GetCursorPos()
        hwnd = win32gui.WindowFromPoint(point)
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        width, height = right - left, bottom - top
        if width <= 20 or height <= 20:
            return None
        return {"left": left, "top": top, "width": width, "height": height}
    except Exception:
        return None
