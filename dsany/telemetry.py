"""Forza Data Out adapter. Independent implementation; wire offsets only."""

import math
import struct
from dataclasses import dataclass, field

from .protocol import OFF, feedback, raw, scale_trigger, vibration, zoned

FH6_ID = 2483190
DEFAULT_SHIFT_MODE = "kick"
SHIFT_MODES = (DEFAULT_SHIFT_MODE, "adaptive", "pulse", "release")
SHIFT_DURATION = 0.100
KICK_RELEASE = 0.020
KICK_THROTTLE = 240 / 255
DEFAULT_SHIFT_GRIP = 1.25

# Match the two trigger blocks emitted by ForzaDualSense 1.4.2's Default
# preset, independently of its HID transport and without touching grip output.
# Its deep-pedal 0x26 packet places 20 in byte 7, unlike standard zoned()
# vibration (byte 9). Keep that quirk local to this exact compatibility preset.
_SHIFT_TAP = raw([0x06, 20, 255])
_SHIFT_DEEP = raw([0x26, 0xFF, 0x03, 0xFF, 0xFF, 0xFF, 0x3F, 20])
_DEEP_PEDAL = 252 / 255
# A brief step in *resistance* across all ten zones, including the end stop.
# A weapon detent disengages after its break point and is unsuitable here.
_SHIFT_PUSH = feedback(0, 8)
BRAKE_PEDAL = zoned([0, 0, 1, 1, 2, 2, 3, 3, 4, 5])
GAS_PEDAL = zoned([0, 0, 1, 1, 1, 1, 1, 2, 2, 2])


def shift_pedals(left, right, brake, throttle, mode, strength, now, started, *, kick_back=False):
    """Temporarily replace only the pedal effects, never the grip waveform."""
    if mode == "release":
        return left, OFF if started <= now < started + 0.040 else right
    if strength <= 0 or not started <= now < started + SHIFT_DURATION:
        return left, right

    def pulse(pedal):
        deep = mode in ("adaptive", "kick") and pedal >= _DEEP_PEDAL
        return scale_trigger(_SHIFT_DEEP if deep else _SHIFT_TAP, strength)

    if mode == "kick" and kick_back:
        # End the previous pedal/limiter effect, then push once. Lowering
        # strength scales the push, not the release timing or pedal position.
        push = OFF if now < started + KICK_RELEASE else scale_trigger(_SHIFT_PUSH, strength)
        return pulse(brake), push
    return pulse(brake), pulse(throttle)


def shift_impulse(age, mode, grip):
    """Multiply only the short gear-change component, before mixing in the road."""
    gain = grip if mode == "kick" else 1.0
    return 0.25 * gain * math.exp(-age / 0.037)


@dataclass
class Effect:
    left: bytes = OFF
    right: bytes = OFF
    amplitude_l: float = 0
    amplitude_r: float = 0
    frequency_l: float = 70
    frequency_r: float = 130
    color: tuple = (78, 112, 245)
    label: str = "等待游戏数据"
    source: str = "idle"
    extra: dict = field(default_factory=dict)


def parse_forza(packet):
    """Horizon 4/5/6 Dash, Motorsport 7 and 2023 Dash. All wheel tuples are FL FR RL RR."""
    length = len(packet)
    if length not in (311, 323, 324, 331):
        reason = (
            "请在游戏中选择 Dash 仪表盘格式"
            if length == 232
            else "需要地平线 323/324 或 Motorsport 311/331 字节"
        )
        raise ValueError(f"不支持的 Forza 数据长度 {length}，{reason}")
    horizon = length in (323, 324)
    shift = 12 if horizon else 0

    def f(offset):
        value = struct.unpack_from("<f", packet, offset)[0]
        if not math.isfinite(value) or abs(value) > 1e9:
            raise ValueError("无效的车辆数据")
        return value

    def integer(offset):
        return struct.unpack_from("<i", packet, offset)[0]

    def wheels(offset):
        return [abs(f(offset + 4 * i)) for i in range(4)]

    if integer(0) not in (0, 1):
        raise ValueError("无效的比赛状态")
    return dict(
        active=bool(packet[0]),
        timestamp=struct.unpack_from("<I", packet, 4)[0],
        layout="Horizon" if horizon else "Motorsport",
        bytes=length,
        rpm=max(0, f(16)),
        idle_rpm=max(0, f(12)),
        max_rpm=max(1, f(8)),
        speed=max(0, f(244 + shift) * 3.6),
        throttle=packet[303 + shift] / 255,
        brake=packet[304 + shift] / 255,
        gear=packet[307 + shift],
        clutch=packet[305 + shift] / 255,
        handbrake=bool(packet[306 + shift]),
        steer=struct.unpack_from("<b", packet, 308 + shift)[0] / 127,
        slip=wheels(84),
        slip_angle=wheels(164),
        combined_slip=wheels(180),
        surface=wheels(148),
        strip=[bool(integer(116 + i * 4)) for i in range(4)],
        water=wheels(132),
        suspension=wheels(68),
        accel_y=f(24),
        torque=f(252 + shift),
        car=integer(212),
        drivetrain=integer(224),
        smash_delta=abs(f(236)) if horizon else 0,
        smash_mass=max(0, f(240)) if horizon else 0,
    )


def unit(x):
    return max(0.0, min(1.0, x))


class ForzaEffects:
    """Short impulses for transients, quiet at idle. Repeated renders never create events."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.last = None
        self.sample_at = self.shift_at = self.impact_at = self.burst_at = -100
        self.full_at = None
        self.kick_back = False
        self.road = [0.0, 0.0]
        self.impact = 0.0

    def accept(self, t, now):
        old = self.last
        if old and (old["car"] != t["car"] or now - self.sample_at > 0.35):
            self.reset()
            old = None
        if old and old["timestamp"] == t["timestamp"]:
            return
        if old:
            dt = ((t["timestamp"] - old["timestamp"]) & 0xFFFFFFFF) / 1000
            if not 0.001 <= dt <= 0.32:
                self.reset()
                old = None
        # Remember a very recent full pedal in case the drivetrain cuts
        # throttle during the actual shift. Check both clocks so a stalled
        # feed or a delayed batch cannot reuse an old high reading.
        if t["throttle"] >= KICK_THROTTLE:
            self.full_at = (now, t["timestamp"])
        elif self.full_at is not None:
            at, stamp = self.full_at
            if now > at + 0.080 or ((t["timestamp"] - stamp) & 0xFFFFFFFF) > 80:
                self.full_at = None
        if old:
            if min(old["gear"], t["gear"]) > 0 and t["gear"] != old["gear"] and t["speed"] > 4:
                self.shift_at = now
                # A transient gear or flapping telemetry must not hold the
                # triggers on. Always allow a release between strong bursts.
                if now >= self.burst_at + SHIFT_DURATION + 0.020:
                    self.burst_at = now
                    # Decide once. R2 travel can dip from the push itself.
                    self.kick_back = t["gear"] > old["gear"] and self.full_at is not None
            prev = t["suspension"]
            motion = [
                min(0.26, max(0, abs(x - y) / dt - 1.15) * 0.014)
                for x, y in zip(prev, old["suspension"])
            ]
            for side in range(2):
                self.road[side] = max(
                    self.road[side] * math.exp(-dt / 0.056), motion[side], motion[side + 2] * 0.8
                )
            delta = t["smash_delta"]
            if (
                delta > 0.04
                and (old["smash_delta"] <= 0.04 or delta - old["smash_delta"] > 0.5)
                and t["smash_mass"] > 0
            ):
                self.impact = min(
                    0.5, 0.08 + math.sqrt(delta) * 0.13 + unit(t["smash_mass"] / 400) * 0.1
                )
                self.impact_at = now
        self.last = t
        self.sample_at = now

    def update(
        self,
        t,
        now,
        road_gain=1.0,
        *,
        shift_mode=DEFAULT_SHIFT_MODE,
        shift_strength=1.0,
        shift_grip=DEFAULT_SHIFT_GRIP,
    ):
        if not t["active"]:
            if self.last:
                self.reset()
            return Effect(label="比赛暂停 · 已释放扳机", source="forza", extra=t)
        self.accept(t, now)
        speed = t["speed"]
        moving = unit((speed - 2) / 20)
        ratio = unit((t["rpm"] - t["idle_rpm"]) / max(1, t["max_rpm"] - t["idle_rpm"]))
        gas = t["throttle"]
        left, right = BRAKE_PEDAL, GAS_PEDAL
        label = "滑行" if speed > 2 else "静止"
        elapsed = max(0, now - self.sample_at)
        # One short bump per wheel and separate texture for a kerb, standing water or dirt.
        road = [0.0, 0.0]
        for side in range(2):
            for wheel in (side, side + 2):
                kerb = (
                    (0.096 + 0.066 * math.sin(2 * math.pi * (9 + speed * 0.08) * now))
                    if t["strip"][wheel]
                    else 0
                )
                water = unit(t["water"][wheel] * 2) * 0.08
                surface = min(0.105, max(0, t["surface"][wheel] - 0.025) * 0.115)
                slip = min(0.055, max(0, t["slip_angle"][wheel] - 0.7) * 0.035)
                road[side] = max(road[side], kerb + surface + water + slip)
            road[side] = (
                (road[side] + self.road[side] * math.exp(-elapsed / 0.056)) * moving * road_gain
            )
        # The engine adds only a low-level texture under load. Coasting and stopped are silent.
        load = unit(abs(t["torque"]) / 300)
        engine = 0.036 * gas * gas * ratio * (0.35 + 0.65 * load) * moving if gas > 0.08 else 0
        if gas > 0.08:
            label = "加速"
        if t["brake"] > 0.1:
            label = "制动"
        if max(road) > 0.027:
            label = "路肩" if any(t["strip"]) else "路面变化"
        if t["handbrake"]:
            left = zoned([0, 0, 2, 3, 3, 4, 4, 4, 4, 4])
            label = "手刹"
        if t["brake"] > 0.32 and speed > 15 and max(t["slip"]) > 1:
            left = vibration(2, 3, 12)
            label = "重刹打滑 · ABS 式脉冲"
        driven = (
            t["slip"][:2]
            if t["drivetrain"] == 0
            else t["slip"][2:]
            if t["drivetrain"] == 1
            else t["slip"]
        )
        if gas > 0.32 and speed > 4 and max(driven) > 1.1 and t["brake"] < 0.1:
            right = vibration(3, 2, 21)
            label = "驱动轮打滑"
        if ratio > 0.945 and gas > 0.45:
            right = vibration(2, 2, 35)
            label = "转速限制"
        kick = impact = 0.0
        if 0 <= now - self.shift_at < 0.13:
            age = now - self.shift_at
            mode = shift_mode if t["layout"] == "Horizon" else "release"
            left, right = shift_pedals(
                left,
                right,
                t["brake"],
                gas,
                mode,
                shift_strength,
                now,
                self.shift_at if mode == "release" else self.burst_at,
                kick_back=self.kick_back,
            )
            kick = shift_impulse(age, mode, shift_grip)
            label = "换挡"
        if 0 <= now - self.impact_at < 0.22:
            impact = self.impact * math.exp(-(now - self.impact_at) / 0.065)
            label = "撞碎障碍物"
        fades = unit(1 - max(0, elapsed - 0.08) / 0.18)
        return Effect(
            left,
            right,
            min(0.65, (engine * 0.45 + road[0] + kick * 0.65 + impact) * fades),
            min(0.65, (engine + road[1] + kick + impact * 0.74) * fades),
            48 if impact else 40 + ratio * 72,
            78 if impact else 74 + ratio * 105,
            (248, 110, 64) if ratio > 0.92 else (78, 112, 245),
            f"{t['layout']} · {speed:.0f} km/h · {label}",
            "forza",
            t,
        )
