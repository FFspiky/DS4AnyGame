"""Read only the three public Kunos telemetry mappings. No game process handles."""

import ctypes
import math
import os
import re
import struct
import threading
import zlib
from contextlib import ExitStack, contextmanager
from ctypes import wintypes
from dataclasses import dataclass

_AC, _ACC = 244210, 805550
_LAYOUT = {_AC: "AC", _ACC: "ACC"}
_LIVE = 2
_FILE_MAP_READ = 0x0004
_PHYSICS = 420  # Through isAIControlled, inclusive
_ACC_PHYSICS = 788  # Through kerbVibration, inclusive
_NOMINAL_TRAVEL = 0.15
_RETRY = 0.5
_STALE = 1.0
_COPY = ctypes.string_at


def _kernel32():
    if os.name != "nt":
        raise OSError("AC/ACC 共享内存仅支持 Windows")
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenFileMappingW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    api.OpenFileMappingW.restype = wintypes.HANDLE
    api.MapViewOfFile.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_size_t,
    )
    api.MapViewOfFile.restype = ctypes.c_void_p
    api.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
    api.UnmapViewOfFile.restype = wintypes.BOOL
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    api.CloseHandle.restype = wintypes.BOOL
    return api


def _failure(action, page):
    code = ctypes.get_last_error() if os.name == "nt" else 0
    if code == 2:
        return OSError(f"等待游戏发布 {page} 共享内存")
    return OSError(f"共享内存 {page} {action} 失败 (Win32 {code})")


@dataclass(frozen=True)
class _View:
    base: int
    size: int

    def read(self, start, size):
        if start < 0 or size <= 0 or start + size > self.size:
            raise ValueError("共享内存读取越界")
        data = _COPY(self.base + start, size)
        if len(data) != size:
            raise ValueError("共享内存数据不完整")
        return data


@contextmanager
def _open_view(api, page, size):
    handle = api.OpenFileMappingW(_FILE_MAP_READ, False, "Local\\acpmf_" + page)
    if not handle:
        raise _failure("OpenFileMappingW", page)
    try:
        base = api.MapViewOfFile(handle, _FILE_MAP_READ, 0, 0, size)
        if not base:
            raise _failure("MapViewOfFile", page)
        try:
            yield _View(base, size)
        finally:
            if not api.UnmapViewOfFile(base):
                raise _failure("UnmapViewOfFile", page)
    finally:
        if not api.CloseHandle(handle):
            raise _failure("CloseHandle", page)


def _version(raw):
    match = re.match(r"\s*[vV]?(\d+)\.(\d+)", raw.decode("utf-16-le", "ignore"))
    return tuple(map(int, match.groups())) if match else None


@dataclass(frozen=True)
class _Car:
    key: int
    max_rpm: int = 9000
    travel: tuple[float, ...] = (_NOMINAL_TRAVEL,) * 4
    extended: bool = False


def _metadata(view, game_id):
    # Windows wchar_t is two bytes. Never copy the driver name fields at 200..397.
    return (
        view.read(0, 60),
        view.read(68, 66),
        view.read(412, 4),
        view.read(420, 16) if game_id == _AC else b"",
    )


def _car(metadata, game_id):
    versions, model, rpm, travel = metadata
    sm, game = _version(versions[:30]), _version(versions[30:])
    if (game_id == _AC and sm and sm >= (1, 8)) or (game_id == _ACC and game == (1, 16)):
        raise ValueError("共享内存版本与当前游戏不符")
    model = model.decode("utf-16-le", "ignore").split("\0", 1)[0]
    key = zlib.crc32(model.encode("utf-8"), game_id) & 0x7FFFFFFF
    (rpm,) = struct.unpack("<i", rpm)
    maxima = _Car.travel
    if travel:
        maxima = tuple(v if 0.02 <= v <= 1 else _NOMINAL_TRAVEL for v in struct.unpack("<4f", travel))
    extended = game_id == _ACC and (sm or game or (0, 0)) >= (1, 8)
    return _Car(key, rpm if 500 <= rpm <= 50000 else 9000, maxima, extended)


def _limit(value, low=0.0, high=1.0):
    if not math.isfinite(value) or abs(value) > 1e9:
        raise ValueError("无效的车辆数据")
    return min(high, max(low, value))


def _sample(game_id, now, car, raw=None):
    """Normalize to the same shape as telemetry.parse_forza, including inactive frames."""
    t = dict(
        active=False,
        timestamp=round(now * 1000) & 0xFFFFFFFF,
        layout=_LAYOUT[game_id],
        bytes=8 if raw is None else len(raw),
        car=car.key,
        idle_rpm=0,
        max_rpm=car.max_rpm,
        rpm=0,
        gear=11,
        speed=0.0,
        throttle=0.0,
        brake=0.0,
        clutch=0.0,
        handbrake=False,
        steer=0.0,
        slip=[0.0] * 4,
        slip_angle=[0.0] * 4,
        combined_slip=[0.0] * 4,
        surface=[0.0] * 4,
        strip=[False] * 4,
        water=[0.0] * 4,
        suspension=[0.0] * 4,
        accel_y=0.0,
        torque=0.0,
        drivetrain=2,
        smash_delta=0.0,
        smash_mass=0.0,
    )
    if raw is None:
        return t
    (ai,) = struct.unpack_from("<i", raw, 416)
    if ai not in (0, 1):
        raise ValueError("无效的车辆控制状态")
    if ai:
        return t
    gas, brake, gear, rpm, steer, speed = struct.unpack_from("<ff4xiiff", raw, 4)
    if not 0 <= gear <= 11 or not 0 <= rpm <= 50000:
        raise ValueError("无效的挡位或转速")
    (clutch,) = struct.unpack_from("<f", raw, 364)
    (vertical_g,) = struct.unpack_from("<f", raw, 48)
    travel = struct.unpack_from("<4f", raw, 184)
    # Some ACC readers report mm. Don't change units for one outlier alone.
    if game_id == _ACC and sum(abs(x) > 1 for x in travel) >= 2:
        travel = tuple(x / 1000.0 for x in travel)
    # One unit per wheel is the traction threshold in ForzaEffects. These are
    # conservative proxies, not tyre-specific peak grip curves.
    wheel_slip = [_limit(abs(x), 0.0, 3.0) for x in struct.unpack_from("<4f", raw, 56)]
    slip = wheel_slip
    if car.extended:
        slip = [_limit(abs(x) / 0.15, 0.0, 3.0) for x in struct.unpack_from("<4f", raw, 640)]
        t["slip_angle"] = [_limit(abs(x) / 0.14, 0.0, 3.0) for x in struct.unpack_from("<4f", raw, 656)]
        (kerb,) = struct.unpack_from("<f", raw, 784)
        # ACC sends one FFB value, not four independent rumble-strip flags.
        t["surface"] = [_limit(abs(kerb))] * 4
    t.update(
        active=True,
        rpm=rpm,
        speed=_limit(speed, 0.0, 1000.0),
        throttle=_limit(gas),
        brake=_limit(brake),
        clutch=_limit(clutch),
        gear=0 if gear == 0 else 11 if gear == 1 else gear - 1,
        steer=_limit(steer, -1.0, 1.0),
        accel_y=_limit(vertical_g, -20.0, 20.0) * 9.80665,
        slip=slip,
        combined_slip=wheel_slip.copy(),
        suspension=[_limit(x / maximum) for x, maximum in zip(travel, car.travel)],
    )
    return t


class AssettoReader:
    """Poll with a monotonic time in seconds. Call close() on focus loss or shutdown."""

    error: str | None

    def __init__(self):
        self._lock = threading.Lock()
        self._api = None
        self._stack = ExitStack()
        self._views = {}
        self._reset()

    def _reset(self):
        self._game = None
        self._packet = self._status = None
        self._progress = self._retry = 0.0
        self.error = None

    def _release(self):
        self._views.clear()
        try:
            self._stack.close()
        except OSError as exc:
            self.error = str(exc)

    def close(self):
        with self._lock:
            self._reset()
            self._release()

    def _view(self, page, size):
        if self._api is None:
            self._api = _kernel32()
        if page not in self._views:
            self._views[page] = self._stack.enter_context(_open_view(self._api, page, size))
        return self._views[page]

    def _waiting(self, now):
        # A mapped view can outlive its producer. Let the old object disappear.
        if now - self._progress >= _STALE:
            if self._status == _LIVE:
                self.error = "等待游戏更新物理数据"
                self._retry = now + _RETRY
            self._release()
        return None

    def _inactive(self, status, now):
        if status not in (0, 1, 3):
            raise ValueError("未知的 AC/ACC 画面状态")
        self.error = None
        if self._status == status:
            return self._waiting(now)
        self._status = status
        self._progress = now
        return _sample(self._game, now, _Car(self._game))

    def _read(self, now):
        if not self._views:
            self._progress = now
        graphics = self._view("graphics", 8)
        (status,) = struct.unpack("<i", graphics.read(4, 4))
        if status != _LIVE:
            return self._inactive(status, now)
        static = self._view("static", 436 if self._game == _AC else 416)
        metadata = _metadata(static, self._game)
        car = _car(metadata, self._game)
        size = _ACC_PHYSICS if car.extended else _PHYSICS
        physics = self._view("physics", size)
        if physics.size != size:
            raise ValueError("共享内存布局已变化，等待重新连接")
        # Different pages have independent counters. Reject a changing physics
        # snapshot, and recheck the graphics status before publishing a live one.
        for _ in range(2):
            raw = physics.read(0, size)
            if raw == physics.read(0, size):
                break
        else:
            return self._waiting(now)
        (status,) = struct.unpack("<i", graphics.read(4, 4))
        if status != _LIVE:
            return self._inactive(status, now)
        (packet,) = struct.unpack_from("<I", raw)
        if self._packet == packet or not any(raw) or metadata != _metadata(static, self._game):
            return self._waiting(now)
        sample = _sample(self._game, now, car, raw)
        self._packet, self._status, self._progress = packet, status, now
        self.error = None
        return sample

    def poll(self, game_id: int, now: float) -> dict | None:
        with self._lock:
            if game_id != self._game:
                self._reset()
                self._release()
                self._game = game_id
            if game_id not in _LAYOUT:
                return None
            if not math.isfinite(now) or now < 0:
                self.error = "无效的采样时间"
                self._release()
                return None
            if now < self._retry:
                return None
            try:
                return self._read(now)
            except (OSError, ValueError, OverflowError, struct.error) as exc:
                self.error = str(exc)
                self._release()
                self._retry = now + _RETRY
                return None
