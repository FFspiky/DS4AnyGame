"""Optional, per-user Windows Startup shortcut for the ordinary desktop app."""

import ctypes as ct
import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path
from uuid import UUID, uuid4

LINK = "DS4AnyGame.lnk"


def _write_shortcut(destination: Path, target: Path):
    """IShellLinkW and IPersistFile. Only the bundled app and --no-browser."""
    ole = ct.WinDLL("ole32")
    ptr, wide = ct.c_void_p, ct.c_wchar_p
    create = ole.CoCreateInstance
    create.argtypes = [ptr, ptr, ct.c_uint, ptr, ct.POINTER(ptr)]
    create.restype = ct.c_long

    def check(result):
        if result < 0:
            raise OSError(f"Windows 快捷方式错误 0x{result & 0xFFFFFFFF:08X}")

    def call(obj, slot, types, *args):
        table = ct.cast(obj, ct.POINTER(ct.POINTER(ptr))).contents
        function = ct.WINFUNCTYPE(ct.c_long, ptr, *types)(table[slot])
        return function(obj, *args)

    def guid(value):
        return (ct.c_ubyte * 16).from_buffer_copy(UUID(value).bytes_le)

    cls = guid("00021401-0000-0000-c000-000000000046")
    shell_link = guid("000214f9-0000-0000-c000-000000000046")
    persist_file = guid("0000010b-0000-0000-c000-000000000046")
    link, file = ptr(), ptr()
    initialized = ole.CoInitializeEx(None, 2)
    if initialized != -2147417850:  # Already in another COM apartment.
        check(initialized)
    try:
        check(create(cls, None, 1, shell_link, ct.byref(link)))
        check(call(link, 20, [wide], str(target)))
        check(call(link, 9, [wide], str(target.parent)))
        check(call(link, 11, [wide], "--no-browser"))
        check(call(link, 7, [wide], "DS4AnyGame · 登录后自动识别游戏"))
        check(call(link, 0, [ptr, ptr], persist_file, ct.byref(file)))
        check(call(file, 6, [wide, ct.c_int], str(destination), 1))
    finally:
        for obj in (file, link):
            if obj.value:
                call(obj, 2, [])
        if initialized >= 0:
            ole.CoUninitialize()


def _folder(kind):
    result = ct.create_unicode_buffer(260)
    if ct.windll.shell32.SHGetFolderPathW(None, kind, None, 0, result) or not result.value:
        raise OSError("无法读取 Windows 用户目录")
    return Path(result.value)


class LoginShortcut:
    """Never adopt, change or delete another program's Startup entry."""

    def __init__(self, executable, startup, local):
        self.executable = executable
        self.link = startup / LINK
        self.receipt = local / "DS4AnyGame" / "login.json"
        self.lock = threading.Lock()
        self.checked = -10
        self.snapshot = {"available": False, "enabled": False, "error": None}

    @classmethod
    def current(cls):
        if os.name != "nt" or not getattr(sys, "frozen", False):
            return None
        exe = Path(sys.executable).resolve()
        if exe.name.lower() != "ds4anygame.exe" or ct.windll.shell32.IsUserAnAdmin():
            return None
        try:
            return cls(exe, _folder(7), _folder(28))  # CSIDL_STARTUP / LOCAL_APPDATA
        except OSError:
            return None

    def _inspect(self):
        if self.link.is_symlink() or self.link.is_junction():
            raise ValueError("登录启动项为链接，请先在系统启动文件夹中核对")
        if not self.link.exists():
            return "missing"
        if not self.link.is_file() or self.link.stat().st_size > 65536:
            raise ValueError("已有同名启动项，未覆盖")
        try:
            if self.receipt.is_symlink() or self.receipt.stat().st_size > 65536:
                raise ValueError("invalid receipt")
            record = json.loads(self.receipt.read_text("utf-8"))
            if (
                record["sha256"] == hashlib.sha256(self.link.read_bytes()).hexdigest()
                and isinstance(record["target"], str)
                and Path(record["target"]).is_absolute()
            ):
                return "current" if Path(record["target"]) == self.executable else "previous"
        except (KeyError, TypeError, ValueError, OSError):
            pass
        raise ValueError("已有同名启动项或快捷方式被修改，未覆盖")

    def status(self):
        if time.monotonic() - self.checked < 5 or not self.lock.acquire(False):
            return self.snapshot
        try:
            try:
                state = self._inspect()
                self.snapshot = {
                    "available": True,
                    "enabled": state != "missing",
                    "moved": state == "previous",
                    "error": None,
                }
            except (OSError, ValueError) as exc:
                reason = str(exc) if isinstance(exc, ValueError) else "无法检查当前用户的启动文件夹"
                self.snapshot = {"available": False, "enabled": False, "error": reason}
            self.checked = time.monotonic()
            return self.snapshot
        finally:
            self.lock.release()

    def set(self, enabled: bool):
        with self.lock:
            try:
                state = self._inspect()
                if state == ("current" if enabled else "missing"):
                    return
                if not enabled:
                    self.link.unlink()
                    self.receipt.unlink(missing_ok=True)
                    return
                self.link.parent.mkdir(parents=True, exist_ok=True)
                self.receipt.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.link.with_name(f".dsany-{uuid4().hex}.lnk")
                meta = self.receipt.with_name(f"{uuid4().hex}.tmp")
                try:
                    _write_shortcut(tmp, self.executable)
                    info = {
                        "target": str(self.executable),
                        "sha256": hashlib.sha256(tmp.read_bytes()).hexdigest(),
                    }
                    meta.write_text(json.dumps(info), "utf-8")
                    # Losing the receipt would leave an unmanaged Startup entry.
                    # Preserve a previous, proven shortcut if metadata can't commit.
                    old = None
                    if state == "previous":
                        if self._inspect() != "previous":
                            raise ValueError("登录启动项已变化，请重新核对")
                        old = self.link.read_bytes()
                        tmp.replace(self.link)
                    else:
                        tmp.rename(self.link)
                    try:
                        meta.replace(self.receipt)
                    except OSError:
                        if (
                            self.link.is_file()
                            and not self.link.is_symlink()
                            and (hashlib.sha256(self.link.read_bytes()).hexdigest() == info["sha256"])
                        ):
                            if old is None:
                                self.link.unlink()
                            else:
                                tmp.write_bytes(old)
                                tmp.replace(self.link)
                        raise
                finally:
                    tmp.unlink(missing_ok=True)
                    meta.unlink(missing_ok=True)
            except OSError as exc:
                raise ValueError("无法更改当前 Windows 用户的启动快捷方式") from exc
            finally:
                self.checked = -10
