"""A small Win32 startup window, independent of the client, CLR and WebView2."""

import ctypes
import os
import sys
import time
from contextlib import ExitStack
from ctypes import byref, c_int, c_ssize_t
from ctypes.wintypes import DWORD, HANDLE, LPCWSTR, MSG, RECT, UINT


def _bind(function, result, *arguments):
    """Declare pointer-sized handles explicitly for the x64 embedded interpreter."""
    function.restype = result
    function.argtypes = arguments
    return function


def _require(handle):
    if not handle:
        if sys.platform == "win32":
            raise ctypes.WinError(ctypes.get_last_error())
        raise OSError("Win32 drawing failed")
    return handle


def _paint(user, gdi, dc, scale, width, height, chinese):
    """Draw the static artwork once. Win32 COLORREF values use 0x00BBGGRR."""
    brush = gdi.GetStockObject(18)  # DC_BRUSH

    def fill(rect, color):
        gdi.SetDCBrushColor(dc, color)
        user.FillRect(dc, byref(rect), brush)

    fill(RECT(0, 0, width, height), 0xE9E6E5)
    fill(RECT(1, 1, width - 1, height - 1), 0xFFFFFF)
    path = os.path.join(
        os.path.dirname(sys.executable), "Lib", "site-packages", "cryox_client", "static", "crystal.ico"
    )
    size = scale(56)
    icon = user.LoadImageW(None, path, 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
    if icon:
        try:
            user.DrawIconEx(dc, (width - size) // 2, scale(32), icon, size, size, 0, None, 3)
        finally:
            user.DestroyIcon(icon)

    def label(text, face, y, pixels, weight, color):
        font = _require(gdi.CreateFontW(-scale(pixels), 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 5, 0, face))
        old = gdi.SelectObject(dc, font)
        try:
            gdi.SetTextColor(dc, color)
            rect = RECT(0, scale(y), width, scale(y + pixels + 10))
            user.DrawTextW(dc, text, -1, byref(rect), 0x25)  # centered single line
        finally:
            gdi.SelectObject(dc, old)
            gdi.DeleteObject(font)

    gdi.SetBkMode(dc, 1)  # transparent
    label("CryoXplorer", "Segoe UI", 97, 25, 600, 0x211D1C)
    status = "正在启动工作台…" if chinese else "Starting workbench…"
    label(status, "Microsoft YaHei UI" if chinese else "Segoe UI", 138, 14, 400, 0x776D68)
    return fill


def _show(stop, notify, user, gdi, chinese):
    """Pump messages on the owning thread until the main window is shown or startup aborts."""
    _bind(user.CreateWindowExW, HANDLE, DWORD, LPCWSTR, LPCWSTR, DWORD, *([c_int] * 4), *([HANDLE] * 4))
    _bind(user.GetDC, HANDLE, HANDLE)
    _bind(user.ReleaseDC, c_int, HANDLE, HANDLE)
    _bind(user.DestroyWindow, c_int, HANDLE)
    _bind(user.ShowWindow, c_int, HANDLE, c_int)
    _bind(user.UpdateWindow, c_int, HANDLE)
    _bind(user.DispatchMessageW, c_ssize_t, ctypes.POINTER(MSG))
    _bind(user.LoadImageW, HANDLE, HANDLE, LPCWSTR, UINT, c_int, c_int, UINT)
    _bind(user.DrawIconEx, c_int, HANDLE, c_int, c_int, HANDLE, c_int, c_int, UINT, HANDLE, UINT)
    _bind(user.DestroyIcon, c_int, HANDLE)
    _bind(user.FillRect, c_int, HANDLE, ctypes.POINTER(RECT), HANDLE)
    _bind(user.DrawTextW, c_int, HANDLE, LPCWSTR, c_int, ctypes.POINTER(RECT), UINT)
    _bind(gdi.CreateCompatibleDC, HANDLE, HANDLE)
    _bind(gdi.CreateCompatibleBitmap, HANDLE, HANDLE, c_int, c_int)
    _bind(gdi.CreateFontW, HANDLE, *([c_int] * 13), LPCWSTR)
    _bind(gdi.SelectObject, HANDLE, HANDLE, HANDLE)
    _bind(gdi.DeleteObject, c_int, HANDLE)
    _bind(gdi.DeleteDC, c_int, HANDLE)
    _bind(gdi.GetStockObject, HANDLE, c_int)
    _bind(gdi.GetDeviceCaps, c_int, HANDLE, c_int)
    _bind(gdi.SetBkMode, c_int, HANDLE, c_int)
    _bind(gdi.SetDCBrushColor, DWORD, HANDLE, DWORD)
    _bind(gdi.SetTextColor, DWORD, HANDLE, DWORD)
    _bind(gdi.BitBlt, c_int, HANDLE, c_int, c_int, c_int, c_int, HANDLE, c_int, c_int, DWORD)

    user.SetProcessDPIAware()  # Match pywebview before the first HWND is created.
    screen = _require(user.GetDC(None))
    try:
        dpi = gdi.GetDeviceCaps(screen, 90) or 96  # LOGPIXELSY
    finally:
        user.ReleaseDC(None, screen)

    def scale(value):
        return round(value * dpi / 96)

    width, height = scale(344), scale(220)
    x = (user.GetSystemMetrics(0) - width) // 2
    y = (user.GetSystemMetrics(1) - height) // 2
    with ExitStack() as resources:
        # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, WS_POPUP | SS_WHITERECT
        hwnd = _require(
            user.CreateWindowExW(0x08000080, "STATIC", "", 0x80000006, x, y, width, height, None, None, None, None)
        )
        resources.callback(user.DestroyWindow, hwnd)
        front = _require(user.GetDC(hwnd))
        resources.callback(user.ReleaseDC, hwnd, front)
        canvas = _require(gdi.CreateCompatibleDC(front))
        resources.callback(gdi.DeleteDC, canvas)
        bitmap = _require(gdi.CreateCompatibleBitmap(front, width, height))
        resources.callback(gdi.DeleteObject, bitmap)
        resources.callback(gdi.SelectObject, canvas, _require(gdi.SelectObject(canvas, bitmap)))
        fill = _paint(user, gdi, canvas, scale, width, height, chinese)
        if stop.is_set():
            return
        user.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        user.UpdateWindow(hwnd)
        msg = MSG()
        start = time.perf_counter()
        first = True
        while not stop.is_set():
            while user.PeekMessageW(byref(msg), None, 0, 0, 1):
                if msg.message in (0x10, 0x12):  # WM_CLOSE, WM_QUIT
                    return
                user.DispatchMessageW(byref(msg))
            # An indeterminate pulse indicates activity without claiming a percentage.
            phase = (time.perf_counter() - start) % 2
            left = scale(77 + 136 * (1 - abs(1 - phase)))
            fill(RECT(scale(77), scale(180), scale(267), scale(183)), 0xF0E9E7)
            fill(RECT(left, scale(180), left + scale(54), scale(183)), 0xC65B40)
            _require(gdi.BitBlt(front, 0, 0, width, height, canvas, 0, 0, 0xCC0020))  # SRCCOPY
            if first:
                _require(gdi.GdiFlush())  # Submit the first frame before recording the timestamp.
                notify("splash_shown")
                first = False
            stop.wait(1 / 30)


def show(stop, notify):
    """A missing GUI resource must not prevent the real window from starting."""
    try:
        if sys.platform == "win32":
            user = ctypes.WinDLL("user32", use_last_error=True)
            gdi = ctypes.WinDLL("gdi32", use_last_error=True)
            chinese = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 4
            _show(stop, notify, user, gdi, chinese)
    except OSError:
        notify("splash_failed")
    finally:
        notify("splash_closed")
