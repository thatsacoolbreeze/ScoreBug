"""Ask Windows to keep a strip of the screen free, the way the taskbar does.

Windows calls such a strip an "app bar". Maximized windows then stop at the bar
instead of running underneath it. All positions here are real pixels.
"""
from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

log = logging.getLogger(__name__)

ABM_NEW, ABM_REMOVE, ABM_QUERYPOS, ABM_SETPOS = 0, 1, 2, 3
EDGES = {"top": 1, "bottom": 3}
MONITOR_DEFAULTTONEAREST = 2
CALLBACK = 0x8000 + 0x53            # WM_APP range; we follow Qt's own signals instead

Rect = tuple[int, int, int, int]    # left, top, right, bottom


class _AppBarData(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
                ("uCallbackMessage", wintypes.UINT), ("uEdge", wintypes.UINT),
                ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM)]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class WindowsShell:
    """The three calls to Windows, kept apart so tests can stand in for them."""

    def __init__(self) -> None:
        self._message = ctypes.WinDLL("shell32").SHAppBarMessage
        self._message.argtypes = [wintypes.DWORD, ctypes.POINTER(_AppBarData)]
        self._message.restype = ctypes.c_size_t
        user = ctypes.WinDLL("user32")
        self._from_point = user.MonitorFromPoint
        self._from_point.argtypes = [wintypes.POINT, wintypes.DWORD]
        self._from_point.restype = wintypes.HMONITOR
        self._info = user.GetMonitorInfoW
        self._info.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]

    def message(self, code: int, hwnd: int, edge: int = 0,
                rect: Rect = (0, 0, 0, 0)) -> tuple[int, Rect]:
        data = _AppBarData(ctypes.sizeof(_AppBarData), hwnd, CALLBACK, edge, wintypes.RECT(*rect), 0)
        result = self._message(code, ctypes.byref(data))
        rc = data.rc
        return result, (rc.left, rc.top, rc.right, rc.bottom)

    def monitor_at(self, x: int, y: int) -> Rect | None:
        info = _MonitorInfo(ctypes.sizeof(_MonitorInfo))
        if not self._info(self._from_point(wintypes.POINT(x, y), MONITOR_DEFAULTTONEAREST),
                          ctypes.byref(info)):
            return None
        rc = info.rcMonitor
        return rc.left, rc.top, rc.right, rc.bottom


class ReservedStrip:
    """At most one reserved strip, for one window."""

    def __init__(self, shell=None) -> None:
        self._shell = shell
        self._hwnd = 0
        self._placed: tuple[int, Rect] | None = None

    @classmethod
    def for_platform(cls, platform: str) -> "ReservedStrip":
        """Real on a Windows desktop; does nothing elsewhere, such as in tests."""
        if sys.platform == "win32" and platform == "windows":
            try:
                return cls(WindowsShell())
            except (OSError, AttributeError):
                log.warning("cannot reserve screen space", exc_info=True)
        return cls()

    @property
    def active(self) -> bool:
        return self._placed is not None

    def monitor_at(self, x: int, y: int) -> Rect | None:
        return self._shell.monitor_at(x, y) if self._shell else None

    def reserve(self, hwnd: int, edge: str, monitor: Rect, height: int) -> Rect | None:
        """Reserve the strip and return where Windows put it, or None if it can't."""
        if self._shell is None:
            return None
        if hwnd != self._hwnd:
            self.release()
            if not self._shell.message(ABM_NEW, hwnd)[0]:
                return None
            self._hwnd = hwnd
        side = EDGES[edge]
        # Windows moves the strip clear of the taskbar and of other app bars, but
        # only shifts the outer edge, so the height has to be put back.
        _, rect = self._shell.message(ABM_QUERYPOS, hwnd, side, self._strip(monitor, edge, height))
        rect = self._strip(rect, edge, height)
        # Setting an unchanged strip would make every window on the screen move again.
        if self._placed != (side, rect):
            _, rect = self._shell.message(ABM_SETPOS, hwnd, side, rect)
            rect = self._strip(rect, edge, height)
            self._placed = (side, rect)
        return rect

    @staticmethod
    def _strip(rect: Rect, edge: str, height: int) -> Rect:
        left, top, right, bottom = rect
        return (left, top, right, top + height) if edge == "top" \
            else (left, bottom - height, right, bottom)

    def lost(self) -> bool:
        """True if Windows forgot the strip, which happens when Explorer restarts."""
        if not self._hwnd or self._shell is None:
            return False
        if not self._shell.message(ABM_NEW, self._hwnd)[0]:
            return False                # already registered, as it should be
        self._placed = None
        return True

    def release(self) -> None:
        if self._hwnd and self._shell is not None:
            self._shell.message(ABM_REMOVE, self._hwnd)
        self._hwnd, self._placed = 0, None
