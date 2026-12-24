"""Output-only feedback for the standard Steam edition of Elden Ring.

No game process, window, file, network or input injection APIs in this module.
All time constants shape haptic envelopes. None estimate game hit windows.
"""

from dataclasses import dataclass, replace
from functools import lru_cache

from .generic import GenericEffects
from .protocol import OFF, feedback, vibration, weapon, zoned
from .telemetry import Effect

APP = 1245620
SCHEMES = {
    "adaptive": "均衡",
    "blade": "轻刃",
    "heavy": "重武器",
    "bow": "弓",
    "crossbow": "弩",
    "staff": "法杖",
}
POWERS = {"soft": 0.68, "normal": 1.0, "strong": 1.24}
DEFAULT = ("adaptive", "normal")
MAX_INPUT_AGE = 0.105
MAX_FOCUS_AGE = 0.15
MAX_HOLD = 6.0
# Seconds to the soft resistance limit and maximum force.
PROFILES = {
    "adaptive": (0.68, 5),
    "blade": (0.47, 4),
    "heavy": (0.89, 6),
    "bow": (0.79, 6),
    "crossbow": (0.18, 4),
    "staff": (0.94, 4),
}


def valid(scheme, power):
    return (
        isinstance(scheme, str)
        and isinstance(power, str)
        and (scheme == "off" or scheme in SCHEMES)
        and power in POWERS
    )


@dataclass(frozen=True, slots=True)
class Pulse:
    label: str
    length: float
    left: float
    lf: int
    right: float
    rf: int


# Separate low thud and short attack. No steady synthetic motor signal.
PULSES = {
    "edge": Pulse("R1 轻触", 0.054, 0.035, 94, 0.14, 162),
    "brace": Pulse("L1 按下", 0.058, 0.13, 87, 0.025, 115),
    "skill": Pulse("L2 越过阻力点", 0.066, 0.21, 119, 0.07, 178),
    "heavy": Pulse("R2 卸力", 0.123, 0.19, 53, 0.43, 83),
    "blade": Pulse("R2 轻刃卸力", 0.067, 0.04, 95, 0.22, 168),
    "adaptive": Pulse("R2 卸力", 0.092, 0.11, 60, 0.31, 113),
    "bow": Pulse("弓弦预设 · 松手", 0.094, 0.10, 94, 0.37, 185),
    "crossbow": Pulse("弩预设 · 扣压", 0.065, 0.08, 84, 0.31, 157),
    "staff": Pulse("法杖预设 · 松手", 0.146, 0.13, 116, 0.26, 179),
    "guard": Pulse("L1 与震动叠加", 0.100, 0.62, 76, 0.20, 168),
    "clash": Pulse("L2 与震动叠加", 0.093, 0.47, 155, 0.41, 198),
    "strike": Pulse("右手与震动叠加", 0.100, 0.22, 68, 0.57, 115),
    "charge": Pulse("R2 阻力到顶", 0.048, 0.04, 65, 0.16, 112),
    "sound": Pulse("按压与低频变化", 0.065, 0.10, 65, 0.13, 123),
}


def _level(raw, gain):
    return max(1, min(7, round(raw * gain)))


def _ramp(scheme, step, gain):
    # Quantised zones bound HID writes even with noisy analogue values.
    n = _level(step, gain)
    if scheme == "crossbow":
        return weapon(2, 6, n)
    if scheme == "bow":
        zones = [0, 1, 1, 2, 2, 3, n - 1, n, n, n]
    elif scheme == "staff":
        zones = [0, 0, 1, 1, 1, 2, n, n, n, n]
    else:
        zones = [0, 0, 1, 1, 2, 2, n - 1, n, n, n]
    return zoned([max(0, min(n, v)) for v in zones])


class Feel:
    def __init__(self, scheme="adaptive", power="normal"):
        if not valid(scheme, power) or scheme == "off":
            raise ValueError("unknown ER feel")
        self.scheme = scheme
        self.power = power
        self.gain = POWERS[power]
        self.focused_at = -100.0
        self.active = False
        self.audio_floor = 0.0
        self.audio_at = -100.0
        self.audio_peak = -100.0
        self.reset()

    def reset(self):
        self.active = False
        self.last_tick = -100.0
        self.held = {}
        self.peaks = {}
        self.started = set()
        self.suppressed = set()
        self.pulses = {}
        self.last_pulse = {}
        self.last_edge = -100.0
        self.last_action = -100.0
        self.last_action_hand = ""
        self.last_motor = -100.0
        self.last_sound = -100.0
        self.style = self.scheme
        self.latched = None
        self.notice = ""
        self.notice_at = -100.0
        self.blocked_until = -100.0
        self.audio_at = self.audio_peak = -100.0
        self.audio_floor = 0.0
        self.cancel_at = None
        self.armed = False
        self.capped = False
        self.last_draw = -100.0
        self.last_action_start = -100.0

    def focus(self, foreground, now):
        if not foreground or now - self.focused_at > MAX_FOCUS_AGE:
            self.reset()
        self.focused_at = now if foreground else -100.0

    def audio(self, level, now):
        # Optional modulation of an existing user gesture, using only the
        # scalar energy from the already enabled playback analysis.
        if not self.active or now - self.focused_at > MAX_FOCUS_AGE:
            return
        if now - self.audio_at > 0.16:
            self.audio_floor = level
        elif level > 0.045 and level > self.audio_floor * 2.1 + 0.018 and now - self.audio_peak > 0.16:
            self.audio_peak = now
        self.audio_floor = 0.82 * self.audio_floor + 0.18 * level
        self.audio_at = now

    def status(self, now, xinput):
        recent = 0 <= now - self.notice_at <= 2.0
        reason = "等待游戏前台"
        if 0 <= now - self.focused_at <= MAX_FOCUS_AGE:
            reason = (
                "等待手柄新输入" if not self.active else "已就绪" if self.armed else "松开按键后恢复"
            )
        return dict(
            ready=self.active
            and self.armed
            and 0 <= now - self.last_tick < MAX_INPUT_AGE
            and 0 <= now - self.focused_at <= MAX_FOCUS_AGE,
            scheme=self.style,
            label=SCHEMES[self.style],
            state=reason,
            last=self.notice if recent else "",
            rumble=bool(xinput and 0 <= now - self.last_motor < 3.0),
        )

    def _pulse(self, kind, now, scale=1.0, interval=0.075):
        if now - self.last_pulse.get(kind, -100.0) < interval:
            return
        self.last_pulse[kind] = now
        self.pulses[kind] = (now, scale)
        self.notice = PULSES[kind].label
        self.notice_at = now

    def _abort(self, until):
        self.armed = False
        self.held.clear()
        self.started.clear()
        self.peaks.clear()
        self.suppressed.clear()
        self.pulses.clear()
        self.latched = None
        self.last_action = -100.0
        self.last_draw = -100.0
        self.style = self.scheme
        self.capped = False
        self.blocked_until = max(self.blocked_until, until)

    def _press(self, key, value, now):
        was = key in self.held
        if value >= (18 if was else 46):
            if not was:
                self.held[key] = now
                self.peaks[key] = value
            self.peaks[key] = max(value, self.peaks[key])
            if now - self.held[key] >= MAX_HOLD:
                self.suppressed.add(key)
            if key not in self.suppressed and key not in self.started and now - self.held[key] >= 0.030:
                self.started.add(key)
                return "down"
        elif was:
            since = self.held.pop(key)
            self.started.discard(key)
            suppressed = key in self.suppressed
            self.suppressed.discard(key)
            if not suppressed and now - since >= 0.035:
                return now - since
        return None

    def _hand(self, side, now):
        self.last_action = now
        self.last_action_hand = side

    def _overlay(self, fx, now):
        best = 0.0
        for name, (start, scale) in list(self.pulses.items()):
            p = PULSES[name]
            age = now - start
            if not 0 <= age < p.length:
                del self.pulses[name]
                continue
            x = age / p.length
            gain = (1 - x) ** 2 * scale * self.gain
            if name == "staff":
                gain = (1 - x) * (0.65 + 0.35 * min(1, x * 4)) * scale * self.gain
            elif name == "bow":
                gain = max(0, 1 - x * 1.75) ** 2 * scale * self.gain
                if 0.54 <= x:
                    gain = 0.32 * scale * self.gain * ((1 - x) / 0.46) ** 2
            for side, level, hz in (("l", p.left, p.lf), ("r", p.right, p.rf)):
                amp = min(0.76, level * gain)
                if amp > getattr(fx, "amplitude_" + side):
                    setattr(fx, "amplitude_" + side, amp)
                    setattr(fx, "frequency_" + side, hz)
                best = max(best, amp)
            if name == "charge" and age < 0.04 and "r2" in self.held:
                fx.right = vibration(3, _level(3 if self.style == "heavy" else 2, self.gain), 28)
            if name in ("guard", "clash") and age < 0.05 and ({"l1", "l2"} & self.held.keys()):
                fx.left = vibration(2, _level(3.5, self.gain), 27 if name == "guard" else 42)
            if name == "strike" and age < 0.047 and "r2" in self.held and "r2" not in self.suppressed:
                fx.right = vibration(2, _level(4, self.gain), 23 if self.style == "heavy" else 31)
        if best > 0.03:
            fx.label = self.notice

    def _motor(self, motors, keys, now):
        # Edges must follow the physical input. Suppress stale commands,
        # retriggers from identical values and long continuous game rumble.
        edge = max((m.onset for m in motors if m.peak >= 0.13), default=-100.0)
        if edge <= self.last_edge or not 0 <= now - edge <= 0.068:
            return
        if self.held and not keys and not self.suppressed and edge >= min(self.held.values()):
            # Wait until the noise filter confirms the button press.
            return
        self.last_edge = edge
        if now - self.last_motor < 0.105:
            return
        self.last_motor = edge
        if edge < self.last_action_start:
            return
        scale = 0.53 + 0.53 * max(m.peak for m in motors)
        if "l2" in keys and self.style not in ("bow", "crossbow", "staff"):
            self._pulse("clash", now, scale)
        elif (
            "r1" in keys
            or "r2" in keys
            or (self.last_action_hand == "right" and now - self.last_action < 0.27)
        ):
            # A motor attack can arrive in the same HID tick as release.
            # Reuse the game's impulse instead of layering two tails.
            for name in ("charge", "adaptive", "blade", "heavy", "bow", "staff", "sound"):
                self.pulses.pop(name, None)
            self._pulse("strike", now, scale)
        elif "l1" in keys and self.style not in ("bow", "crossbow"):
            self._pulse("guard", now, scale)

    def render(
        self,
        inputs,
        stamp,
        now,
        motors,
        base=None,
        *,
        icons=None,
        sight=False,
        hud=None,
        hud_events=(),
        audio=False,
    ):
        """Compose only the controller output. Never mutate or replay inputs."""
        if (
            not 0 <= now - stamp < MAX_INPUT_AGE
            or not -0.010 <= now - self.focused_at <= MAX_FOCUS_AGE
            or any(k not in inputs for k in ("b0", "b1", "b2", "l2", "r2"))
        ):
            if self.active:
                self.reset()
            return Effect()
        if not 0 <= now - self.last_tick < MAX_INPUT_AGE:
            self.reset()
        self.active = True
        self.last_tick = now
        b0, b1, b2 = (inputs[k] for k in ("b0", "b1", "b2"))
        raw = {
            "l1": 255 if b1 & 1 else 0,
            "r1": 255 if b1 & 2 else 0,
            "l2": inputs["l2"],
            "r2": inputs["r2"],
        }
        fx = base or Effect()
        fx.left = fx.right = OFF
        # Triangle+shoulder changes grip. Menu, PS, touchpad, D-pad and
        # dodge cancel synthetic forces. Holding Circle becomes a sprint.
        blocked = bool(b0 & 0x80 or b0 & 15 != 8 or b1 & 0x30 or b2 & 3)
        circle = bool(b0 & 0x40)
        if circle and self.cancel_at is None:
            self.cancel_at = now
            self._abort(now + 0.24)
        elif not circle:
            self.cancel_at = None
        if blocked:
            self._abort(now + (0.65 if b1 & 0x30 or b2 & 3 else 0.10))
        if not self.armed:
            if blocked or now < self.blocked_until or max(raw.values()) >= 18:
                return fx
            self.armed = True
            self.last_edge = now
            self.last_action_start = now
        events = {k: self._press(k, v, now) for k, v in raw.items()}
        keys = self.started - self.suppressed
        equip = icons or {}
        selected = self.scheme
        if selected == "adaptive":
            right = equip.get("right")
            selected = "crossbow" if right == "crossbow" else "bow" if sight else right
            if selected not in SCHEMES:
                selected = "adaptive"
        if self.latched is None and ("r1" in self.held or "r2" in self.held):
            self.latched = selected
        self.style = style = self.latched or selected
        ranged = style in ("bow", "crossbow")
        duration, peak = PROFILES[style]
        for k, change in events.items():
            if change == "down":
                self._hand("left" if k[0] == "l" else "right", now)
                self.last_action_start = self.held[k]
                if k == "l1" and not ranged:
                    self._pulse("brace", now, 0.8)
                if k == "r1" and not ranged:
                    self._pulse("edge", now, 0.8 if style != "heavy" else 1.2)
                if k == "r1" and style == "crossbow":
                    self._pulse("crossbow", now)
            elif isinstance(change, float) and k in ("r1", "r2"):
                self._hand("right", now)
                if (k == "r2" or style == "bow") and style != "crossbow":
                    gain = min(1.0, change / duration)
                    threshold = 60 if k == "r2" else 1
                    if self.peaks[k] >= threshold and now - self.last_motor > 0.075:
                        if style == "bow":
                            self.last_draw = now
                        if "ammo_1" not in hud_events and "ammo_2" not in hud_events:
                            self._pulse(style, now, (0.32 + 0.66 * gain) * (0.62 if sight else 1.0))
        pressed = keys & {"r1", "r2"}
        if "l1" in keys:
            fx.left = feedback(
                3, _level(1 if ranged else 3 if equip.get("left") == "shield" else 2, self.gain)
            )
            fx.label = "L1 · 左侧支撑"
        if "l2" in keys:
            if style == "staff":
                fx.left = _ramp(
                    "staff", 2 + round(2 * min(1, (now - self.held["l2"]) / 0.64)), self.gain
                )
            else:
                fx.left = weapon(2, 6, _level(2 if ranged else 3, self.gain))
            fx.label = "L2 · 按压段落"
            if (
                self.peaks["l2"] >= 155
                and self.last_pulse.get("skill", -100.0) < self.held["l2"]
                and now - self.held["l2"] < 0.5
            ):
                self._pulse("skill", now, 0.62 if ranged else 1)
        if "r2" in pressed or (style == "bow" and "r1" in pressed):
            k = "r2" if "r2" in pressed else "r1"
            age = now - self.held[k]
            pressure = min(1.0, self.peaks[k] / 238)
            progress = min(1.0, age / duration)
            n = 2 + round((peak - 2) * (0.28 * pressure + 0.72 * progress))
            fx.right = _ramp(style, n, self.gain)
            fx.label = SCHEMES[style] + (" · 弓弦张力" if style == "bow" else " · 右侧按压")
            if (
                style == "crossbow"
                and self.peaks[k] >= 145
                and self.last_pulse.get("crossbow", -100.0) < self.held[k]
            ):
                self._pulse("crossbow", now)
            if (
                not self.capped
                and progress >= 1
                and pressure >= 0.55
                and style not in ("bow", "crossbow", "staff")
            ):
                self._pulse("charge", now, 0.8)
                self.capped = True
        else:
            self.capped = False
        self._motor(motors, keys, now)
        if (
            audio
            and self.audio_peak > self.last_sound
            and 0 <= now - self.audio_peak < 0.065
            and 0 <= self.audio_peak - self.last_action < 0.18
            and now - self.last_motor > 0.09
        ):
            self.last_sound = self.audio_peak
            self._pulse("sound", now, 0.8, 0.17)
        if not audio:
            self.audio_peak = self.audio_at = -100.0
        if "r1" not in self.held and "r2" not in self.held:
            self.latched = None
        if "ammo_1" in hud_events or "ammo_2" in hud_events:
            self.pulses.pop("bow", None)
        self._overlay(fx, now)
        if fx.left != OFF or fx.right != OFF or self.pulses:
            fx.source = "eldenring"
        if hud is not None:
            # A bar, ammo counter or reticle remains independent evidence.
            # Do not keep static equipment tension after a real release.
            if "ammo_2" in hud_events and sight:
                fx.right = OFF
            for side in ("l", "r"):
                a = "amplitude_" + side
                if getattr(hud, a) > getattr(fx, a):
                    setattr(fx, a, getattr(hud, a))
                    setattr(fx, "frequency_" + side, getattr(hud, "frequency_" + side))
                    fx.label = hud.label
                    fx.source = "eldenring"
            if (
                sight
                and "ammo_2" not in hud_events
                and not pressed
                and not self.suppressed
                and now - self.last_draw >= 0.16
            ):
                fx.right = feedback(5, _level(1, self.gain))
                fx.source = "eldenring"
                fx.label = "精确瞄准界面"
        return fx


DEMOS = {
    f"pad_er_{scheme}_{power}": "联机手感 · " + name
    for scheme, name in SCHEMES.items()
    for power in POWERS
}


@lru_cache(maxsize=18)
def _demo(kind):
    scheme, power = kind.removeprefix("pad_er_").split("_")
    pad = Feel(scheme, power)
    generic = GenericEffects()
    frames = []
    for n in range(150):
        now = n * 0.01
        pad.focus(True, now)
        raw = dict(
            b0=8,
            b1=int(5 <= n < 31),
            b2=0,
            l2=190 if 115 <= n < 136 else 0,
            r2=min(246, 25 * (n - 28)) if 30 <= n < 106 else 0,
        )
        if n in (20, 25, 110, 114):
            generic.update({20: (0.66, 0.27), 110: (0.37, 0.60)}.get(n, (0.0, 0.0)), raw, now)
        base = generic.render("auto", raw, now, APP)
        fx = pad.render(raw, now, now, generic.motors, base) if n < 145 else Effect()
        fx.source = "test"
        fx.label = "模拟演示 · " + DEMOS[kind]
        frames.append(fx)
    return tuple(frames)


def preview(kind, age):
    # Engine.render applies the user's global gain to its own copy.
    return replace(_demo(kind)[min(149, max(0, int(age * 100)))], extra={})
