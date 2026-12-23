"""Best-effort vDS 0.4.0-rc1 activity indicators, independent of ownership.

The daemon has no per-port counters on its control interface. Follow only new
aggregate entries after our own attach, while there is exactly one local export.
Do not read raw button reports or infer amplitudes from transport activity.
"""

import os
import stat
import time
from pathlib import Path

_LIMIT = 128 * 1024
_FRESH = 6.0
_PORT = "usbip://127.0.0.1:3240/1-"


def _log_path():
    # SHGetFolderPathW(CSIDL_COMMON_APPDATA), independent of the environment.
    if os.name != "nt":
        return None
    import ctypes

    buf = ctypes.create_unicode_buffer(261)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x23, None, 0, buf) != 0:
        return None
    base = Path(buf.value)
    if not base.is_absolute() or len(base.drive) != 2:
        return None
    if ctypes.windll.kernel32.GetDriveTypeW(base.anchor) != 3:  # DRIVE_FIXED
        return None
    return base / "vDS" / "vdsd.log"


def _regular(path):
    for entry in (path, *path.parents):
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            return False
        if entry == path and not stat.S_ISREG(info.st_mode):
            return False
    return True


class NativeActivity:
    def __init__(self):
        self.path = None
        self.offset = 0
        self.identity = None
        self.export = None
        self.hits = {}

    def arm(self):
        try:
            path = _log_path()
            if path and _regular(path):
                info = path.stat()
                self.path = path
                self.identity = (info.st_dev, info.st_ino)
                self.offset = info.st_size
        except OSError:
            self.path = None

    def _disable(self):
        self.path = None
        self.hits = {}
        self.export = None

    def poll(self, address, export, ports):
        if self.path is None:
            return
        if ports.count(_PORT) != 1 or (self.export and self.export != export):
            self._disable()
            return
        try:
            if not _regular(self.path):
                self._disable()
                return
            with self.path.open("rb", buffering=0) as stream:
                info = os.fstat(stream.fileno())
                size = info.st_size - self.offset
                if self.identity != (info.st_dev, info.st_ino) or not 0 <= size <= _LIMIT:
                    self._disable()
                    return
                if not size:
                    return
                stream.seek(self.offset)
                data = stream.read(size)
        except (ValueError, OSError):
            self._disable()
            return
        # Re-read a partial final line next time. Never keep the text or a file handle.
        end = data.rfind(b"\n") + 1
        self.offset += end
        marker = f"virtual={export} bluetooth=hid:{address} ".encode("ascii").lower()
        now = time.monotonic()
        hits = self.hits.copy()
        for line in data[:end].splitlines():
            if len(line) > 4096:
                self._disable()
                return
            fields = line.split(b"|", 3)
            if len(fields) != 4:
                continue
            _, scope, _, msg = fields
            if scope == b"daemon" and msg.startswith(b"Windows bridge "):
                if msg.startswith(b"Windows bridge started ") and not self.export:
                    if not msg.lower().startswith(b"windows bridge started " + marker):
                        self._disable()
                        return
                    self.export = export
                elif self.export or msg.startswith(b"Windows bridge stopped"):
                    self._disable()
                    return
            if not self.export:
                continue
            if scope == b"input-control" and msg.startswith(b"hid in forwarded count="):
                count = msg[23:]
                if count.isdigit() and count.lstrip(b"0"):
                    hits["input"] = now
            elif scope == b"usb" and msg == b"hid out length=48 applied=yes report_id=2":
                hits["hid"] = now
            elif scope == b"output" and msg.startswith(b"audio summary "):
                fields = dict(x.split(b"=", 1) for x in msg.split() if b"=" in x)
                delta = fields.get(b"sent_delta", b"")
                if (
                    fields.get(b"active") == fields.get(b"pcm_active") == b"yes"
                    and delta.isdigit()
                    and delta.lstrip(b"0")
                ):
                    hits["pcm"] = now
        self.hits = hits

    def view(self):
        if not self.export:
            return None
        hits = self.hits
        now = time.monotonic()
        return {k: k in hits and now - hits[k] < _FRESH for k in ("input", "hid", "pcm")}
