"""Tiny, client-relative foreground HUD strips. Never open a desktop DC."""

import ctypes as c
import os
import struct
from ctypes import wintypes as wt
from pathlib import PureWindowsPath


def _bind(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.argtypes = args
    fn.restype = result
    return fn


def scale_bounds(box, size):
    """Support standard 16:9 windowed/borderless clients with default UI scale."""
    width, height = size
    if not (1280 <= width <= 3840 and 720 <= height <= 2160 and abs(width * 9 - height * 16) <= 36):
        raise ValueError("unsupported client size")
    x, y, right, bottom = box
    if not (0 <= x < right <= 1600 and 0 <= y < bottom <= 900 and bottom - y <= 64):
        raise ValueError("invalid HUD strip")
    left, top = round(width * x / 1600), round(height * y / 900)
    return left, top, round(width * right / 1600) - left, round(height * bottom / 900) - top


class WindowReader:
    """Query only the foreground image path. No window enumeration, focus or input changes."""

    def __init__(self):
        if os.name != "nt":
            raise OSError("Windows only")
        u, g, k = (c.WinDLL(dll, use_last_error=True) for dll in ("user32", "gdi32", "kernel32"))
        handle, ptr, integer = wt.HANDLE, c.c_void_p, c.c_int
        self.front = _bind(u, "GetForegroundWindow", wt.HWND)
        self.visible = _bind(u, "IsWindowVisible", wt.BOOL, wt.HWND)
        self.iconic = _bind(u, "IsIconic", wt.BOOL, wt.HWND)
        self.pid = _bind(u, "GetWindowThreadProcessId", wt.DWORD, wt.HWND, c.POINTER(wt.DWORD))
        self.open_process = _bind(k, "OpenProcess", handle, wt.DWORD, wt.BOOL, wt.DWORD)
        self.image_path = _bind(
            k, "QueryFullProcessImageNameW", wt.BOOL, handle, wt.DWORD, wt.LPWSTR, c.POINTER(wt.DWORD)
        )
        self.close = _bind(k, "CloseHandle", wt.BOOL, handle)
        self.dpi = _bind(u, "SetThreadDpiAwarenessContext", handle, handle)
        self.rect = _bind(u, "GetClientRect", wt.BOOL, wt.HWND, c.POINTER(wt.RECT))
        self.get_dc = _bind(u, "GetDC", wt.HDC, wt.HWND)
        self.release_dc = _bind(u, "ReleaseDC", integer, wt.HWND, wt.HDC)
        self.create = _bind(g, "CreateCompatibleDC", wt.HDC, wt.HDC)
        self.destroy = _bind(g, "DeleteDC", wt.BOOL, wt.HDC)
        self.dib = _bind(
            g, "CreateDIBSection", handle, wt.HDC, ptr, wt.UINT, c.POINTER(ptr), handle, wt.DWORD
        )
        self.select = _bind(g, "SelectObject", handle, wt.HDC, handle)
        self.delete = _bind(g, "DeleteObject", wt.BOOL, handle)
        self.blit = _bind(
            g,
            "BitBlt",
            wt.BOOL,
            wt.HDC,
            integer,
            integer,
            integer,
            integer,
            wt.HDC,
            integer,
            integer,
            wt.DWORD,
        )
        self.flush = _bind(g, "GdiFlush", wt.BOOL)

    def foreground(self, expected):
        """Check the active game without taking a device context or reading pixels."""
        return self._matches(self.front(), expected)

    def _matches(self, window, expected):
        return bool(self._matched_pid(window, expected))

    def foreground_pid(self, expected):
        """Only the visible foreground process at the exact approved image path."""
        return self._matched_pid(self.front(), expected)

    def _matched_pid(self, window, expected):
        if not window or window != self.front() or not self.visible(window) or self.iconic(window):
            return False
        pid = wt.DWORD()
        if not self.pid(window, c.byref(pid)) or not pid.value:
            return False
        handle = self.open_process(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            length = wt.DWORD(4096)
            buf = c.create_unicode_buffer(length.value)
            if not self.image_path(handle, 0, buf, c.byref(length)):
                return False
            if PureWindowsPath(buf.value) != expected or self.front() != window:
                return False
            return pid.value
        finally:
            self.close(handle)

    def _strip(self, source, target, box, size):
        import numpy as np

        x, y, w, h = scale_bounds(box, size)
        width, height = box[2] - box[0], box[3] - box[1]
        header = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = c.c_void_p()
        bitmap = self.dib(source, header, 0, c.byref(bits), None, 0)
        if not bitmap:
            raise OSError()
        old = None
        try:
            old = self.select(target, bitmap)
            if not old or not bits.value:
                raise OSError()
            # SRCCOPY only. No CAPTUREBLT, full-screen or PrintWindow fallback.
            if not self.blit(target, 0, 0, w, h, source, x, y, 0x00CC0020) or not self.flush():
                raise OSError()
            raw = (c.c_ubyte * (w * h * 4)).from_address(bits.value)
            bgra = np.frombuffer(raw, np.uint8).reshape(h, w, 4)
            rows = ((np.arange(height) + 0.5) * h / height).astype(int)
            cols = ((np.arange(width) + 0.5) * w / width).astype(int)
            # Advanced indexing makes an independent copy before the bitmap is destroyed.
            return bgra[rows[:, None], cols, 2::-1]
        finally:
            if old:
                self.select(target, old)
            self.delete(bitmap)

    def read(self, expected, boxes):
        if not expected.is_absolute():
            return None
        window = self.front()
        if not self._matches(window, expected):
            return None
        original = self.dpi(-4)  # Per-monitor v2, scoped to this sampling thread only.
        if not original:
            raise OSError()
        try:
            bounds = wt.RECT()
            if not self.rect(window, c.byref(bounds)):
                return None
            size = bounds.right, bounds.bottom
            for box in boxes:
                scale_bounds(box, size)
            if not window or window != self.front():
                return None
            dc = self.get_dc(window)
            if not dc:
                raise OSError()
            try:
                target = self.create(dc)
                if not target:
                    raise OSError()
                try:
                    strips = []
                    for box in boxes:
                        if window != self.front():
                            return None
                        strips.append(self._strip(dc, target, box, size))
                finally:
                    self.destroy(target)
            finally:
                self.release_dc(window, dc)
            if not self._matches(window, expected):
                return None
            if not self.rect(window, c.byref(bounds)) or size != (bounds.right, bounds.bottom):
                return None
            return strips
        finally:
            self.dpi(original)
