"""Bounded, event-sensitive translation of real Xbox motor commands.

A motor envelope is not weapon telemetry. Never label an inferred pulse as
a confirmed game action. Specialized trigger curves are opt-in per game.
"""

import math
from dataclasses import dataclass

from .game_feel import TITLES, shape
from .protocol import OFF, bow, feedback, vibration, weapon, zoned
from .telemetry import Effect

STYLES = ("auto", "free", "classic", "pistol", "bow", "melee", "pedals")
STYLE_NAMES = {
    "auto": "动态反馈",
    "free": "自由扳机",
    "classic": "双马达直映",
    "pistol": "射击预设",
    "bow": "弓箭预设",
    "melee": "近战预设",
    "pedals": "踏板预设",
}
STALE = 2.0


@dataclass
class Motor:
    value: float = 0
    touched: float = -100
    changed: float = -100
    onset: float = -100
    peak: float = 0
    stop: float = -100
    release: float = 0

    def level(self, now):
        if now - self.touched >= STALE:
            return 0.0
        if not self.value:
            age = now - self.stop
            if age >= 0.048:
                return 0.0
            # A game may stop a pulse between two 10.67 ms audio packets.
            return self.release * max(0.0, 1 - age / 0.048) ** 2
        # A steady command gradually settles. Retransmitting the same motor
        # values refreshes the timeout, but does not re-trigger the attack.
        sustain = self.value * (0.32 + 0.25 * math.exp(-max(0.0, now - self.changed) / 0.5))
        attack = 0.17 * self.peak * math.exp(-max(0.0, now - self.onset) / 0.045)
        return min(0.74, sustain + attack)

    def update(self, value, now):
        value = max(0.0, min(1.0, value))
        old = self.value if now - self.touched < STALE else 0.0
        if old > 0 and value == 0:
            self.release = self.level(now)
            self.stop = now
        if value == 0 and old == 0:
            self.peak = 0
        rise = value - old
        if rise > 0.04:
            self.peak = rise
            self.onset = now
        if abs(rise) > 0.035:
            self.changed = now
        self.value = value
        self.touched = now
        return rise


class GenericEffects:
    def __init__(self):
        self.motors = (Motor(), Motor())
        self.hits = [-100.0, -100.0]
        self.forces = [0, 0]
        self.held = [None, None]
        self.draw_peak = 0.0
        self.bow_release = -100.0
        self.release_draw = 0.0

    def update(self, levels, inputs, now):
        rise = max(motor.update(value, now) for motor, value in zip(self.motors, levels))
        # Brief impulse only when there is both a motor attack AND real
        # trigger pressure. The shape is fixed for its duration, limiting HID
        # traffic even for games which update rumble on every frame.
        if rise < 0.14:
            return
        for side, key in enumerate(("l2", "r2")):
            if inputs.get(key, 0) >= 53 and now - self.hits[side] >= 0.075:
                self.hits[side] = now
                self.forces[side] = 1 + round(min(1.0, rise) * 2)

    def render(self, style, inputs, now, game_id=None):
        fx = Effect()
        left, right = (max(0.0, min(1.0, inputs.get(key, 0) / 255)) for key in ("l2", "r2"))
        for side, pressure in enumerate((left, right)):
            if pressure >= 0.085 and self.held[side] is None:
                self.held[side] = now
            if pressure <= 0.045:
                self.held[side] = None
                self.hits[side] = -100.0
        motor_l, motor_r = self.motors
        if style == "classic":
            fx.amplitude_l, fx.amplitude_r = (
                m.value * 0.7 if now - m.touched < STALE else 0 for m in (motor_l, motor_r)
            )
        else:
            fx.amplitude_l = motor_l.level(now)
            fx.amplitude_r = motor_r.level(now)
            # Keep large/slow and small/fast channels distinct. Avoid flat
            # constant pitch at all levels or mixing into the opposite grip.
            fx.frequency_l = (
                45 + 34 * motor_l.value + 13 * math.exp(-max(0.0, now - motor_l.onset) / 0.052)
            )
            fx.frequency_r = (
                98 + 50 * motor_r.value + 29 * math.exp(-max(0.0, now - motor_r.onset) / 0.036)
            )
        if fx.amplitude_l or fx.amplitude_r:
            fx.source = "rumble"
            fx.label = "Xbox 震动 · " + STYLE_NAMES[style]
        elif style in ("pistol", "bow", "melee", "pedals"):
            fx.source = "preset"
            fx.label = STYLE_NAMES[style]
        pulses = [0 <= now - start < 0.072 for start in self.hits]
        if style == "auto" and game_id in TITLES:
            shape(TITLES[game_id], fx, self.motors, inputs, pulses, self.forces, now)
        elif style == "auto":
            if pulses[0]:
                fx.left = vibration(2, self.forces[0], 18)
            if pulses[1]:
                fx.right = vibration(2, self.forces[1], 24)
        elif style == "pistol":
            fx.left = feedback(1, 1) if left > 0.06 else OFF
            fx.right = vibration(2, min(4, self.forces[1] + 1), 28) if pulses[1] else weapon(3, 6, 2)
        elif style == "bow":
            start = self.held[1]
            if start is not None:
                tension = 0.45 * right + 0.55 * min(1.0, max(0.0, now - start) / 0.88)
                self.draw_peak = max(tension, self.draw_peak)
                self.bow_release = -100.0
                fx.right = bow(1, 7, 1 + round(tension * 4), 3)
                fx.left = feedback(1, 1) if left > 0.08 else OFF
            else:
                if self.draw_peak >= 0.46:
                    self.bow_release = now
                    self.release_draw = self.draw_peak
                self.draw_peak = 0
                if now - self.bow_release < 0.125:
                    age = now - self.bow_release
                    fx.amplitude_r = max(
                        fx.amplitude_r, 0.32 * self.release_draw * math.exp(-age / 0.044)
                    )
                    fx.frequency_r = 172 - 480 * age
                    fx.label = "弓箭预设 · 松弦"
                else:
                    fx.right = bow(1, 7, 1, 2)
        elif style == "melee":
            if left > 0.06:
                fx.left = vibration(1, 3, 16) if pulses[0] else feedback(2, 2)
            if right > 0.06:
                fx.right = OFF if pulses[1] else zoned([0, 0, 1, 1, 2, 2, 3, 3, 2, 1])
        elif style == "pedals":
            fx.left = (
                vibration(2, 2, 12)
                if left > 0.38 and pulses[0]
                else zoned([0, 0, 1, 1, 2, 2, 3, 3, 4, 5])
            )
            fx.right = (
                vibration(3, 1, 22)
                if right > 0.3 and pulses[1]
                else zoned([0, 0, 1, 1, 1, 1, 1, 2, 2, 2])
            )
        return fx
