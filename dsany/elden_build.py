"""Local Steam 1245620 build hint. Windows version resources only, no image execution."""

import ctypes as c
import os
from ctypes import wintypes as wt
from functools import lru_cache
from pathlib import Path

from .window_read import _bind

SUPPORTED = "2.7.2.0"


def _metadata(path):
    v = c.WinDLL("version.dll", winmode=0x800)
    size_of = _bind(v, "GetFileVersionInfoSizeW", wt.DWORD, wt.LPCWSTR, c.POINTER(wt.DWORD))
    load = _bind(v, "GetFileVersionInfoW", wt.BOOL, wt.LPCWSTR, wt.DWORD, wt.DWORD, c.c_void_p)
    query = _bind(
        v, "VerQueryValueW", wt.BOOL, c.c_void_p, wt.LPCWSTR, c.POINTER(c.c_void_p), c.POINTER(wt.UINT)
    )
    count = size_of(path, None)
    if not 52 <= count <= 4 * 1024 * 1024:
        raise ValueError("invalid version resource")
    data = c.create_string_buffer(count)
    if not load(path, 0, count, data):
        raise OSError("version unavailable")

    def field(key, width=1):
        addr = c.c_void_p()
        n = wt.UINT()
        if not query(data, key, c.byref(addr), c.byref(n)) or not addr.value or not n.value:
            raise ValueError("missing metadata")
        length = width * n.value
        if not c.addressof(data) <= addr.value <= c.addressof(data) + count - length:
            raise ValueError("out of range metadata")
        return c.string_at(addr.value, length)

    fixed = field("\\")
    if len(fixed) < 52 or fixed[:4] != b"\xbd\x04\xef\xfe":
        raise ValueError("invalid version header")
    ms = int.from_bytes(fixed[16:20], "little")
    ls = int.from_bytes(fixed[20:24], "little")
    version = f"{ms >> 16}.{ms & 65535}.{ls >> 16}.{ls & 65535}"
    pair = field(r"\VarFileInfo\Translation")
    if len(pair) < 4:
        raise ValueError("missing language")
    lang = int.from_bytes(pair[:2], "little")
    code = int.from_bytes(pair[2:4], "little")
    name = field(f"\\StringFileInfo\\{lang:04x}{code:04x}\\ProductName", 2)
    title = "".join(ch for ch in name.decode("utf-16-le") if ch.isalnum() or ch.isspace()).lower()
    return title, lang & 0x3FF, version


@lru_cache(maxsize=2)
def _checked(image, size, mtime):
    title, lang, version = _metadata(image)
    if title != "elden ring":
        return "未确认本体版本"
    if version != SUPPORTED or lang != 9:
        return f"本体 {version} · 插件不支持此版本"
    return f"本体 {version} · 符合插件版本要求"


def hint(root):
    if (
        os.name != "nt"
        or not root
        or str(root).startswith(("\\\\", "//"))
        or not Path(root).is_absolute()
    ):
        return ""
    image = Path(root) / "Game" / "eldenring.exe"
    try:
        info = image.stat()
        return _checked(str(image), info.st_size, info.st_mtime_ns)
    except (OSError, ValueError, AttributeError):
        return "未确认本体版本"
