"""Event-led driving feel from measured vehicle motion, with quiet idle/coast."""

import math

from .protocol import OFF, vibration, zoned
from .telemetry import Effect


def _grounded(v):
    return v.get("engine_on", True) and not v.get("in_air")


def _slipping(v):
    return abs(v.get("speed", 0)) > 3 and (v.get("skidding") or abs(v.get("slip", 0)) > 0.25)


def _rpm_ratio(v, rpm):
    maximum = v.get("max_rpm", 8000)
    return max(0, min(1, rpm / maximum)) if maximum > 0 else 0


class DrivingEffects:
    def __init__(self):
        self.previous = None
        self.at = self.accel = self.road = self.bias = self.rpm = 0
        self.shift_at = self.slip_at = self.limit_at = -100

    def accept(self, v, now, sample_dt=None):
        previous = self.previous
        elapsed = now - self.at
        dt = elapsed if sample_dt is None else sample_dt
        same = (
            previous
            and previous.get("id") == v.get("id")
            and 0 < elapsed < 0.3
            and 0.005 < dt < 0.3
            and _grounded(v)
            and _grounded(previous)
            and "speed" in v
            and "speed" in previous
        )
        speed = abs(v.get("speed", 0))
        acceleration = (speed - abs(previous["speed"])) / dt if same else 0
        if not same or abs(acceleration) >= 60:
            # No synthetic shifts, bumps or pedal kicks across teleports and missing samples.
            self.accel = self.road = self.bias = 0
            self.rpm = v.get("rpm", 0)
            self.shift_at = self.slip_at = self.limit_at = -100
        else:
            self.accel += (acceleration - self.accel) * (1 - math.exp(-dt / 0.12))
            self._road(v, previous, dt, speed)
            gear, old = v.get("gear", 0), previous.get("gear", 0)
            if speed > 1 and gear > 0 and old > 0 and gear != old:
                self.shift_at = now
            if _slipping(v) and not _slipping(previous) and now - self.slip_at > 0.35:
                self.slip_at = now
            old_ratio = _rpm_ratio(previous, self.rpm)
            if "rpm" in v and "rpm" in previous:
                self.rpm += (v["rpm"] - self.rpm) * (1 - math.exp(-dt / 0.08))
                if old_ratio <= 0.95 < _rpm_ratio(v, self.rpm) and now - self.limit_at > 0.35:
                    self.limit_at = now
            else:
                self.rpm = v.get("rpm", 0)
        self.previous, self.at = v, now

    def _road(self, v, previous, dt, speed):
        if speed <= 1 or "vz" not in v or "vz" not in previous:
            self.road = self.bias = 0
            return
        az = (v["vz"] - previous["vz"]) / dt
        if abs(az) >= 120:
            self.road = self.bias = 0
            return
        road = min(0.22, max(0, abs(az) - 2) * 0.008)
        self.road *= math.exp(-dt / 0.07)
        if road <= self.road:
            return
        self.road, self.bias = road, 0
        # The world-space right axis rising during an upward jolt suggests a right bump.
        # Roll alone never adds energy. Older streams keep their original stereo mix.
        if az > 2 and "right_z" in v and "right_z" in previous:
            rate = (v["right_z"] - previous["right_z"]) / dt
            if 0.10 < abs(rate) < 3:
                self.bias = math.copysign(min(0.65, (abs(rate) - 0.10) * 1.5), rate)

    def render(self, v, inputs, now, road_gain=1.0):
        fx = Effect(source="cyberpunk", label="赛博朋克 2077 · 驾驶", color=(210, 195, 45))
        if not v.get("engine_on", True):
            fx.label += " · 熄火"
            return fx
        if v.get("in_air"):
            fx.label += " · 腾空"
            return fx
        # The first fifth stays free. Maximum brake force is 4/8.
        fx.left = zoned([0, 0, 1, 1, 2, 2, 3, 3, 4, 4])
        fx.right = zoned([0, 0, 1, 1, 1, 1, 1, 2, 2, 2])
        speed = abs(v.get("speed", 0))
        fx.label += f" · {speed * 3.6:.0f} km/h"
        if speed <= 1 or now - self.at >= 0.25:
            return fx
        gas, brake = inputs.get("r2", 0) / 255, inputs.get("l2", 0) / 255
        ratio = _rpm_ratio(v, self.rpm)
        load = max(0.15, min(1, 0.35 + max(0, self.accel) / 9))
        engine = 0.035 * gas * gas * ratio * load if gas > 0.08 else 0
        brake_body = min(0.04, max(0, -self.accel - 2) * 0.005) * brake if speed > 2 else 0
        road_gain = max(0, min(1, road_gain))
        road = self.road * road_gain * math.exp(-max(0, now - self.at - 0.04) / 0.07)
        fx.amplitude_l = engine * 0.45 + road * (1 - max(0, self.bias)) + brake_body
        fx.amplitude_r = engine + road * 0.75 * (1 + min(0, self.bias))
        fx.frequency_l, fx.frequency_r = 35 + ratio * 65, 65 + ratio * 90
        if road > 0.025:
            fx.label += " · 路面冲击"
        if _slipping(v):
            # Do not hold a vibrating trigger or body buzz for a latched slip flag.
            age = now - self.slip_at
            if 0 <= age < 0.20 and road_gain > 0:
                texture = 0.035 + 0.035 * (0.5 + 0.5 * math.sin(now * 2 * math.pi * 19))
                texture *= min(1, (0.20 - age) / 0.08) * road_gain
                fx.amplitude_l += texture
                fx.amplitude_r += texture * 0.6
                if brake > 0.25:
                    fx.left = vibration(2, 2, 13)
                elif gas > 0.2:
                    fx.right = vibration(3, 1, 22)
            fx.label += " · 抓地变化"
        shift_age = now - self.shift_at
        if 0 <= shift_age < 0.12:
            kick = 0.18 * math.exp(-shift_age / 0.035)
            fx.amplitude_l += kick * 0.6
            fx.amplitude_r += kick
            if shift_age < 0.045:
                fx.right = OFF
            fx.label += " · 换挡"
        if ratio > 0.95 and gas > 0.5:
            if 0 <= now - self.limit_at < 0.12:
                fx.right = vibration(3, 2, 35)
                fx.amplitude_r += 0.035
            fx.label += " · 转速限制"
        fx.amplitude_l = min(0.4, fx.amplitude_l)
        fx.amplitude_r = min(0.4, fx.amplitude_r)
        return fx
