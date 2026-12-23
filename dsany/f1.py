"""EA SPORTS F1 UDP v1 → ForzaEffects samples. No socket or device access."""

import math
import struct
from collections import deque
from typing import NamedTuple

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 20777
TIMEOUT = 0.75

# Exact packed lengths indexed by m_packetId, including the header. The game
# year can differ from the selected compatibility format.
_SIZES = {
    2023: (1349, 644, 1131, 45, 1306, 1107, 1352, 1239, 1020, 1218, 953, 1460, 231, 217),
    2024: (1349, 753, 1285, 45, 1350, 1133, 1352, 1239, 1020, 1306, 953, 1460, 231, 237, 101),
    2025: (1349, 753, 1285, 45, 1284, 1133, 1352, 1239, 1042, 954, 1041, 1460, 231, 273, 101, 1131),
    2026: (
        1325,
        926,
        1399,
        45,
        1470,
        1233,
        1448,
        1445,
        1134,
        1062,
        1133,
        1460,
        231,
        273,
        104,
        1231,
        269,
    ),
}
_HEADER = struct.Struct("<HBBBBBQfIIBB")
_CONTROLS = struct.Struct("<HfffBbHBB")
_MOTION, _SESSION, _LAP, _EVENT, _PARTICIPANTS = range(5)
_TELEMETRY, _STATUS = 6, 7
_MOTION_EX = 13
# Subjective texture by EA surface code. Kerbs and water have separate channels.
_TEXTURE = {2: 0.05, 3: 0.75, 4: 0.85, 5: 0.55, 6: 0.50, 7: 0.45, 9: 0.65, 10: 0.12, 11: 0.55}
_ZERO = (0.0,) * 4


class _Header(NamedTuple):
    format: int
    year: int
    major: int
    minor: int
    version: int
    kind: int
    uid: int
    seconds: float
    frame: int
    overall: int
    player: int
    secondary: int

    @property
    def slots(self):
        return 24 if self.format == 2026 else 22


def _header(data):
    if not isinstance(data, (bytes, bytearray)) or len(data) < _HEADER.size:
        raise ValueError("F1 数据包头不完整")
    h = _Header(*_HEADER.unpack_from(data))
    sizes = _SIZES.get(h.format)
    if not sizes or h.version != 1 or h.kind >= len(sizes):
        raise ValueError(f"不支持的 F1 格式 {h.format} / v{h.version} / ID {h.kind}")
    if len(data) != sizes[h.kind]:
        raise ValueError(f"F1 {h.format} ID {h.kind} 应为 {sizes[h.kind]} 字节，收到 {len(data)}")
    if any(i >= h.slots and i != 255 for i in (h.player, h.secondary)):
        raise ValueError("F1 玩家车位越界")
    _finite(h.seconds)
    return h


def _finite(*values):
    if any(not math.isfinite(v) or abs(v) > 1e9 for v in values):
        raise ValueError("F1 遥测数值无效")


def _wheels(values):
    # EA RL RR FL FR -> Forza FL FR RL RR
    return values[2:] + values[:2]


def _order(a, b):
    """Signed uint32 frame difference. Only the overall counter survives flashbacks."""
    delta = a.overall - b.overall if a.overall or b.overall else a.frame - b.frame
    return ((delta + 0x80000000) & 0xFFFFFFFF) - 0x80000000


def _decode(h, data):
    """Read the primary player only. Validate before changing any stream state."""
    if h.kind == _SESSION:
        if data[43] > 1 or data[44] > 1:
            raise ValueError("F1 暂停或观战标志无效")
        return bool(data[43]), bool(data[44])
    if h.kind == _EVENT:
        return bytes(data[29:33])
    if h.player == 255:
        return None

    base = _HEADER.size
    if h.kind == _PARTICIPANTS:
        if data[base] > h.slots:
            raise ValueError("F1 参赛车辆数越界")
        stride = (len(data) - base - 1) // h.slots
        return data[base + 1 + stride * h.player + (8 if h.format == 2026 else 5)]
    if h.kind == _LAP:
        offset = base + (50 * h.player + 42 if h.format == 2023 else 57 * h.player + 44)
        return struct.unpack_from("<BB", data, offset)  # Driver and result status
    if h.kind == _MOTION:
        if h.format == 2026:
            g = struct.unpack_from("<h", data, base + 54 * h.player + 40)[0] / 1000.0
        else:
            g = struct.unpack_from("<f", data, base + 60 * h.player + 44)[0]
        _finite(g)
        return g * 9.80665
    if h.kind == _MOTION_EX:
        # This packet already refers to the player. There is no car stride.
        positions = struct.unpack_from("<4f", data, base)
        ratios = struct.unpack_from("<4f", data, base + 64)
        angles = struct.unpack_from("<4f", data, base + 80)
        _finite(*positions, *ratios, *angles)
        return _wheels(positions), _wheels(ratios), _wheels(angles)
    if h.kind == _STATUS:
        stride = 59 if h.format == 2026 else 55
        start = base + stride * h.player
        limit, idle = struct.unpack_from("<HH", data, start + 17)
        ice, mguk = struct.unpack_from("<ff", data, start + 29)
        _finite(ice, mguk)
        paused = data[start + stride - 1]
        if paused > 1:
            raise ValueError("F1 联机暂停标志无效")
        return limit, idle, ice + mguk, bool(paused)
    if h.kind == _TELEMETRY:
        stride = 59 if h.format == 2026 else 60
        start = base + stride * h.player
        speed, gas, steer, brake, clutch, gear, rpm, drs, lights = _CONTROLS.unpack_from(data, start)
        if not (
            0 <= gas <= 1
            and -1 <= steer <= 1
            and 0 <= brake <= 1
            and clutch <= 100
            and -1 <= gear <= 8
            and drs <= 1
            and lights <= 100
        ):
            raise ValueError("F1 车辆控制数据无效")
        surfaces = _wheels(struct.unpack_from("<4B", data, start + stride - 4))
        return speed, gas, steer, brake, clutch, gear, rpm, bool(drs), lights, surfaces
    return None


class F1Parser:
    """One local game per instance. Supply monotonic seconds, including to fresh()."""

    def __init__(self):
        self._generation = 0
        self.reset()

    def reset(self) -> None:
        """Forget the sender, including completed session IDs and frame watermarks."""
        self._retired = deque(maxlen=4)
        self._switch_at = -math.inf
        self._latest = None
        self._emitted = None
        self._clear()

    def _clear(self):
        self._generation += 1
        self._cache = {}
        self._last = None
        self._timestamp = 0
        self._sample_at = -math.inf
        self._motion_valid = None
        self._active = False
        self._ended = False
        self._boundary = None
        self._event = None
        self._blocked = set()

    def fresh(self, now: float) -> bool:
        """Can the last sample still drive effects? Check even on ticks without UDP."""
        return self._active and 0 <= now - self._sample_at < TIMEOUT

    def _store(self, h, now, value):
        prior = self._cache.get(h.kind)
        if prior and _order(h, prior[0]) < 0:
            return
        if prior and _order(h, prior[0]) == 0:
            # A pause flag can change without advancing the simulation.
            if h.kind not in (_SESSION, _STATUS) or value == prior[2]:
                return
        self._cache[h.kind] = h, now, value
        if h.kind == _SESSION:
            stop = any(value)  # paused or spectating
        elif h.kind == _STATUS:
            stop = value[3]  # networkPaused for this car
        elif h.kind == _LAP:
            driver, result = value
            stop = driver == 0 or result != 2
        else:
            return

        # A resume flag alone must never reactivate a previously held sample.
        was_blocked = bool(self._blocked)
        if stop:
            self._blocked.add(h.kind)
        else:
            self._blocked.discard(h.kind)
        if bool(self._blocked) != was_blocked:
            self._active = False
            self._boundary = h
            self._generation += 1
            self._cache.pop(_MOTION_EX, None)
            self._cache.pop(_MOTION, None)

    def _get(self, kind, h, now, ttl, default):
        item = self._cache.get(kind)
        if item:
            source, received, value = item
            if (
                _order(h, source) >= 0
                and 0 <= now - received < ttl
                and 0 <= h.seconds - source.seconds < ttl
            ):
                return value
        return default

    def feed(self, data: bytes, now: float) -> dict | None:
        """Parse a single datagram. Only a new primary Car Telemetry emits a sample."""
        if not math.isfinite(now):
            raise ValueError("F1 接收时间无效")
        h = _header(data)
        if h.kind not in (
            _MOTION,
            _SESSION,
            _LAP,
            _EVENT,
            _PARTICIPANTS,
            _TELEMETRY,
            _STATUS,
            _MOTION_EX,
        ):
            return None
        value = _decode(h, data)
        if h.kind == _EVENT and value not in (b"SSTA", b"SEND", b"FLBK"):
            return None

        prev = self._latest
        order = 0
        if prev and (prev.uid != h.uid or prev.format != h.format):
            if prev.uid != h.uid:
                # Protect a live session from late packets, but allow recovery
                # if a stray foreign UID was the last thing heard on this port.
                if h.uid in self._retired:
                    if now - max(self._switch_at, self._sample_at) < TIMEOUT:
                        return None
                    self._retired.remove(h.uid)
                self._retired.append(prev.uid)
                self._switch_at = now
            self._clear()
        elif prev:
            order = _order(h, prev)
            if self._boundary and _order(h, self._boundary) < 0:
                return None
            if order < 0:
                # A later auxiliary packet may beat telemetry to the receiver.
                # Never go back behind an emitted frame or across a stream switch.
                if h.player != prev.player or h.kind == _EVENT:
                    return None
                if self._last and _order(h, self._last) < 0:
                    return None
            if self._ended and not (h.kind == _EVENT and value == b"SSTA"):
                return None
            if h.player != prev.player or (order > 0 and h.seconds < prev.seconds):
                # A forward overall frame with a rewound game clock is a flashback.
                session_blocked = _SESSION in self._blocked
                self._clear()
                self._boundary = h
                if session_blocked:
                    self._blocked.add(_SESSION)
        if order >= 0:
            self._latest = h

        if h.kind == _EVENT:
            if self._event == (h, value):
                return None
            self._clear()
            self._event = h, value
            self._boundary = h
            self._ended = value == b"SEND"
            return None
        if h.player == 255 and h.kind != _SESSION:
            return None  # No local car, commonly a spectator
        if h.kind != _TELEMETRY:
            self._store(h, now, value)
            return None

        key = (h.format, h.uid, h.player, h.overall, h.frame)
        if self._emitted == key or (self._last and _order(h, self._last) <= 0):
            return None
        self._emitted = key
        if self._last and now - self._sample_at >= TIMEOUT:
            self._generation += 1
            self._motion_valid = None
        # On the starting grid sessionTime can stay at 0 for hundreds of
        # different frames. ForzaEffects still needs a moving millisecond clock.
        ms = round(h.seconds * 1000)
        if self._last:
            step = ms - round(self._last.seconds * 1000)
            if step <= 0:
                step = max(1, round((now - self._sample_at) * 1000))
            ms = self._timestamp + step
        self._timestamp = ms & 0xFFFFFFFF
        self._last = h
        self._sample_at = now
        self._active = not self._blocked
        return self._sample(h, now, value, len(data))

    def _sample(self, h, now, controls, size):
        speed, gas, steer, brake, clutch, gear, rpm, drs, lights, surfaces = controls
        limit, idle, power, _ = self._get(_STATUS, h, now, 0.35, (0, 0, 0.0, False))
        if not limit or idle >= limit:
            limit, idle = 15000, 3500
        torque = power * 60 / (math.tau * rpm) if rpm >= 500 else 0.0

        motion = self._get(_MOTION_EX, h, now, 0.15, None)
        valid = motion is not None
        if self._motion_valid is not None and self._motion_valid != valid:
            # Break ForzaEffects' delta history when suspension is lost or acquired.
            self._generation += 1
        self._motion_valid = valid
        positions, ratios, angles = motion or (_ZERO, _ZERO, _ZERO)
        # EA supplies physical wheel data, ForzaEffects expects a normalized
        # grip threshold and suspension travel. Calibration is documented in docs/.
        slip = [abs(x) / 0.15 for x in ratios]
        slip_angle = [abs(x) / 0.14 for x in angles]
        suspension = (
            [min(1.0, max(0.0, (x + 30.0) / 140.0)) for x in positions] if valid else list(_ZERO)
        )
        return dict(
            active=self._active,
            timestamp=self._timestamp,
            session_time=h.seconds,
            layout="F1 25 · 2026" if h.format == 2026 else f"F1 {h.format % 100}",
            bytes=size,
            car=self._generation * 32 + h.player,
            drivetrain=1,
            speed=speed,
            rpm=rpm,
            idle_rpm=idle,
            max_rpm=limit,
            torque=torque,
            throttle=gas,
            brake=brake,
            steer=steer,
            clutch=clutch / 100.0,
            gear=max(0, gear),
            handbrake=False,
            slip=slip,
            slip_angle=slip_angle,
            combined_slip=list(map(math.hypot, slip, slip_angle)),
            suspension=suspension,
            accel_y=self._get(_MOTION, h, now, 0.15, 0.0),
            surface=[_TEXTURE.get(x, 0.0) for x in surfaces],
            strip=[x == 1 for x in surfaces],
            water=[0.25 if x == 8 else 0.0 for x in surfaces],
            smash_delta=0.0,
            smash_mass=0.0,
            # Extra diagnostics are JSON-safe. Never expose participant names.
            packet_format=h.format,
            game_year=h.year,
            session_uid=str(h.uid),
            player_index=h.player,
            race_number=self._get(_PARTICIPANTS, h, now, 12.0, None),
            frame=h.frame,
            overall_frame=h.overall,
            f1_gear=gear,
            drs=drs,
            rev_lights=lights,
            surface_type=list(surfaces),
            motion_ex=valid,
            suspension_position=list(positions),
            wheel_slip_ratio=list(ratios),
            wheel_slip_angle=list(angles),
        )
