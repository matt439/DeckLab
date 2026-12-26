"""Zero-dependency Windows system tray integration for Deck Lab Simulator.

Uses Python's standard-library ``ctypes`` against Win32 ``Shell_NotifyIconW``
with zero ``Pillow`` or ``pystray`` dependencies. Cleanly returns ``False`` on
non-Windows platforms or headless sessions without an interactive taskbar.
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import webbrowser
from collections.abc import Callable
from pathlib import Path

from . import APP_NAME, brand_assets_dir, companion_assets_dir, resource_root

WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_ENDSESSION = 0x0016
WM_COMMAND = 0x0111
WM_TIMER = 0x0113
WM_CONTEXTMENU = 0x007B
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_TRAY = 0x8001  # WM_APP + 1

NIM_ADD = 0x00000000
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
IDI_APPLICATION = 32512

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
TPM_LEFTALIGN = 0x0000
TPM_BOTTOMALIGN = 0x0020
TPM_NONOTIFY = 0x0080
TPM_RETURNCMD = 0x0100

ID_OPEN = 1001
ID_QUIT = 1002
_STOP_TIMER_ID = 1


def find_icon_path() -> Path | None:
    """Locate the bundled ``decklab.ico`` asset, or return ``None``."""
    candidates = (
        companion_assets_dir() / "decklab.ico",
        brand_assets_dir() / "icons" / "decklab.ico",
        resource_root() / "build" / "decklab.ico",
    )
    for path in candidates:
        if path.is_file():
            return path
    return None


class _TrayController:
    """Platform-independent tray action dispatcher for double-click and menu items."""

    def __init__(self, url_fn: Callable[[], str], on_quit: Callable[[], None]):
        self.url_fn = url_fn
        self.on_quit = on_quit
        self._quitting = False

    def open_app(self) -> None:
        try:
            webbrowser.open(self.url_fn())
        except Exception:  # noqa: BLE001
            pass

    def quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self.on_quit()

    def handle_menu_command(self, cmd: int) -> bool:
        """Execute a menu command id; returns ``True`` when the tray should exit."""
        if cmd == ID_OPEN:
            self.open_app()
            return False
        if cmd == ID_QUIT:
            self.quit_app()
            return True
        return False

    def handle_tray_callback(self, event: int, show_menu: Callable[[], int]) -> bool:
        """Handle a taskbar icon callback event; returns ``True`` when quitting."""
        if event == WM_LBUTTONDBLCLK:
            self.open_app()
            return False
        if event in (WM_RBUTTONUP, WM_CONTEXTMENU):
            return self.handle_menu_command(show_menu())
        return False


def _build_win32_types():
    """Define Win32 structures and callback types lazily (Windows only)."""
    from ctypes import wintypes

    lresult = ctypes.c_ssize_t
    wndproc = ctypes.WINFUNCTYPE(lresult, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", wndproc),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HCURSOR),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    class _NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", _GUID),
            ("hBalloonIcon", wintypes.HICON),
        ]

    return wintypes, lresult, wndproc, _WNDCLASSEXW, _NOTIFYICONDATAW


def _bind_win32(wintypes, lresult, wndclasstype, nidtype):
    """Return configured (user32, shell32, kernel32) DLL handles with 64-bit-safe signatures."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    user32.RegisterClassExW.argtypes = [ctypes.POINTER(wndclasstype)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user32.UnregisterClassW.restype = wintypes.BOOL
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = lresult
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = lresult
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
    user32.SetTimer.restype = ctypes.c_size_t
    user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
    user32.KillTimer.restype = wintypes.BOOL

    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    user32.LoadIconW.restype = wintypes.HICON
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL

    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.SetMenuDefaultItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
    user32.SetMenuDefaultItem.restype = wintypes.BOOL
    user32.TrackPopupMenu.argtypes = [
        wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, wintypes.HWND, ctypes.c_void_p,
    ]
    user32.TrackPopupMenu.restype = wintypes.UINT
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL

    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(nidtype)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL

    return user32, shell32, kernel32


def _run_win32_tray(controller: _TrayController, stop_event: threading.Event | None) -> bool:
    wintypes, lresult, wndproc_t, wndclass_t, nid_t = _build_win32_types()
    user32, shell32, kernel32 = _bind_win32(wintypes, lresult, wndclass_t, nid_t)

    hinst = kernel32.GetModuleHandleW(None)
    class_name = f"DeckLabTray_{os.getpid()}_{id(controller)}"
    wm_taskbar = user32.RegisterWindowMessageW("TaskbarCreated")

    icon_path = find_icon_path()
    hicon = None
    owns_icon = False
    if icon_path is not None:
        hicon = user32.LoadImageW(None, str(icon_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if hicon:
            owns_icon = True
    if not hicon:
        hicon = user32.LoadIconW(None, IDI_APPLICATION)

    nid = nid_t()
    nid.cbSize = ctypes.sizeof(nid_t)
    nid.uID = 1
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
    nid.uCallbackMessage = WM_TRAY
    nid.hIcon = hicon
    nid.szTip = APP_NAME

    icon_added = False
    class_registered = False
    timer_set = False
    hwnd = None

    def show_context_menu(win: int) -> int:
        hmenu = user32.CreatePopupMenu()
        if not hmenu:
            return 0
        try:
            user32.AppendMenuW(hmenu, MF_STRING, ID_OPEN, f"Open {APP_NAME}")
            user32.SetMenuDefaultItem(hmenu, ID_OPEN, 0)
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(hmenu, MF_STRING, ID_QUIT, "Quit")
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(win)
            flags = TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RETURNCMD | TPM_NONOTIFY
            cmd = int(user32.TrackPopupMenu(hmenu, flags, pt.x, pt.y, 0, win, None))
            user32.PostMessageW(win, WM_NULL, 0, 0)
            return cmd
        finally:
            user32.DestroyMenu(hmenu)

    def _wndproc(win, msg, wparam, lparam):
        if msg == WM_TRAY:
            event = int(lparam) & 0xFFFF
            try:
                controller.handle_tray_callback(event, lambda: show_context_menu(win))
            finally:
                if controller._quitting and user32.IsWindow(win):
                    user32.DestroyWindow(win)
            return 0
        if msg == WM_COMMAND:
            try:
                controller.handle_menu_command(int(wparam) & 0xFFFF)
            finally:
                if controller._quitting and user32.IsWindow(win):
                    user32.DestroyWindow(win)
            return 0
        if msg == WM_TIMER and stop_event is not None and stop_event.is_set():
            user32.DestroyWindow(win)
            return 0
        if wm_taskbar and msg == wm_taskbar and icon_added:
            shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
            return 0
        if msg == WM_ENDSESSION and wparam:
            controller.quit_app()
            if user32.IsWindow(win):
                user32.DestroyWindow(win)
            return 0
        if msg == WM_CLOSE:
            user32.DestroyWindow(win)
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(win, msg, wparam, lparam)

    wndproc_cb = wndproc_t(_wndproc)
    wc = wndclass_t()
    wc.cbSize = ctypes.sizeof(wndclass_t)
    wc.lpfnWndProc = wndproc_cb
    wc.hInstance = hinst
    wc.hIcon = hicon
    wc.lpszClassName = class_name

    try:
        if not user32.RegisterClassExW(ctypes.byref(wc)):
            return False
        class_registered = True

        hwnd = user32.CreateWindowExW(0, class_name, APP_NAME, 0, 0, 0, 0, 0, None, None, hinst, None)
        if not hwnd:
            return False

        nid.hWnd = hwnd
        if not shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
            return False
        icon_added = True

        if stop_event is not None:
            timer_set = bool(user32.SetTimer(hwnd, _STOP_TIMER_ID, 250, None))

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        return True
    finally:
        if timer_set and hwnd and user32.IsWindow(hwnd):
            user32.KillTimer(hwnd, _STOP_TIMER_ID)
        if icon_added:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        if hwnd and user32.IsWindow(hwnd):
            user32.DestroyWindow(hwnd)
        if class_registered:
            user32.UnregisterClassW(class_name, hinst)
        if owns_icon and hicon:
            user32.DestroyIcon(hicon)


def run_tray(
    url_fn: Callable[[], str],
    on_quit: Callable[[], None],
    *,
    stop_event: threading.Event | None = None,
) -> bool:
    """Run the Windows system tray icon on the current thread.

    Returns ``True`` if the tray ran and exited cleanly, or ``False`` on
    non-Windows platforms or when a taskbar icon cannot be created so callers
    can fall back to waiting for shutdown signals.
    """
    if sys.platform != "win32":
        return False
    controller = _TrayController(url_fn, on_quit)
    try:
        return _run_win32_tray(controller, stop_event)
    except Exception:  # noqa: BLE001 - safe fallback on headless Windows hosts
        return False
