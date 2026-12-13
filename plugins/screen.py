"""Screen plugin: look at the PC's monitors from the phone (view only).

Needs Pillow (see requirements.txt). Without it this plugin is skipped and
the rest of PC Remote works as before.
"""
from __future__ import annotations

import ctypes
import io
import time
from ctypes import wintypes

from PIL import ImageGrab

from pcremote.registry import Param, ParamError

MAX_SIDE = 1920
JPEG_QUALITY = 70
WAKE_POLL_SECONDS = 0.1
WAKE_TIMEOUT_SECONDS = 3.0
LOCKED_MESSAGE = "Can't see the screen. The PC may be locked."
SCREENSAVER_MESSAGE = "Can't see the screen. The screensaver didn't close."

# Monitor = (left, top, right, bottom, is_primary), in physical pixels.


def name_monitors(monitors: list[tuple]) -> list[str]:
    """Name monitors by where they sit relative to the primary one."""
    primary = next((i for i, m in enumerate(monitors) if m[4]), 0)
    px = (monitors[primary][0] + monitors[primary][2]) / 2
    py = (monitors[primary][1] + monitors[primary][3]) / 2
    names, seen = [], {}
    for i, (left, top, right, bottom, _) in enumerate(monitors):
        if i == primary:
            base = "Main"
        else:
            dx, dy = (left + right) / 2 - px, (top + bottom) / 2 - py
            if abs(dx) >= abs(dy):
                base = "Left" if dx < 0 else "Right"
            else:
                base = "Above" if dy < 0 else "Below"
        seen[base] = seen.get(base, 0) + 1
        names.append(base if seen[base] == 1 else f"{base} {seen[base]}")
    return names


# --- Windows helpers -----------------------------------------------------------

_PER_MONITOR_AWARE_V2 = -4
_SPI_GETSCREENSAVERRUNNING = 0x0072
_WM_CLOSE = 0x0010
_DESKTOP_READOBJECTS = 0x0001
_DESKTOP_WRITEOBJECTS = 0x0080


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def list_monitors() -> list[tuple]:
    """All monitors in physical pixels (per-monitor DPI aware)."""
    user32 = ctypes.windll.user32
    set_ctx = user32.SetThreadDpiAwarenessContext
    set_ctx.argtypes = [ctypes.c_ssize_t]
    set_ctx.restype = ctypes.c_ssize_t
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                       ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    found: list[tuple] = []

    def on_monitor(hmonitor, _hdc, _rect, _data):
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
            r = info.rcMonitor
            found.append((r.left, r.top, r.right, r.bottom, bool(info.dwFlags & 1)))
        return True

    old = set_ctx(_PER_MONITOR_AWARE_V2)
    try:
        user32.EnumDisplayMonitors(None, None, callback_type(on_monitor), 0)
    finally:
        if old:
            set_ctx(old)
    return found


def screensaver_running() -> bool:
    running = wintypes.BOOL()
    ctypes.windll.user32.SystemParametersInfoW(_SPI_GETSCREENSAVERRUNNING, 0, ctypes.byref(running), 0)
    return bool(running.value)


def wake() -> int:
    """Close a running screensaver; returns how many of its windows were asked to close.

    The screensaver runs on its own "Screen-saver" desktop, which fake mouse or
    keyboard input from this program cannot reach, so its windows are sent
    WM_CLOSE instead (Microsoft's documented way). Nothing happens if that
    desktop does not exist.
    """
    user32 = ctypes.windll.user32
    user32.OpenDesktopW.restype = wintypes.HANDLE
    desktop = user32.OpenDesktopW("Screen-saver", 0, False, _DESKTOP_READOBJECTS | _DESKTOP_WRITEOBJECTS)
    if not desktop:
        return 0
    closed = []

    def close(hwnd, _data):
        if user32.IsWindowVisible(hwnd):
            user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
            closed.append(hwnd)
        return True

    try:
        user32.EnumDesktopWindows(desktop, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(close), 0)
    finally:
        user32.CloseDesktop(desktop)
    return len(closed)


# --- plugin --------------------------------------------------------------------

def register(remote, grab=ImageGrab.grab, monitors=list_monitors,
             screensaver_running=screensaver_running, wake=wake, sleep=time.sleep):
    names = name_monitors(monitors()) or ["Main"]
    choices = ["Main"] + [n for n in names if n != "Main"]

    @remote.image("screen.view", "Screen", group="Screen", refresh=1.0, icon="monitor",
                  params=[Param("screen", "Screen", "choice", default="Main", choices=choices)])
    def view(screen):
        current = monitors()
        by_name = dict(zip(name_monitors(current), current))
        if screen not in by_name:
            raise ParamError("That screen isn't connected.")
        saver_on = screensaver_running()
        if saver_on:
            wake()
            for _ in range(round(WAKE_TIMEOUT_SECONDS / WAKE_POLL_SECONDS)):
                sleep(WAKE_POLL_SECONDS)
                saver_on = screensaver_running()
                if not saver_on:
                    break
        left, top, right, bottom, _ = by_name[screen]
        try:
            img = grab(bbox=(left, top, right, bottom), all_screens=True)
        except OSError:
            raise RuntimeError(SCREENSAVER_MESSAGE if saver_on else LOCKED_MESSAGE) from None
        if max(img.size) > MAX_SIDE:
            img.thumbnail((MAX_SIDE, MAX_SIDE))
        out = io.BytesIO()
        img.convert("RGB").save(out, "JPEG", quality=JPEG_QUALITY)
        return out.getvalue(), "image/jpeg"
