"""Game-state events and the public DSX legacy UDP adapter.

The DSX authenticated named-pipe endpoint is deliberately not implemented.
This application uses its own name and only the documented legacy UDP format.
"""

import json
import math
from dataclasses import replace

from . import grip_preset, spire
from .hollow import render_hollow
from .protocol import OFF, bow, clamp, dsx_trigger, feedback, vibration, weapon
from .telemetry import Effect

KINDS = {
    "state",
    "fire",
    "bow_draw",
    "bow_release",
    "bow_cancel",
    "melee",
    "block",
    "gallop",
    "reload",
    "damage",
    "footstep",
    "charge",
    "impact",
    "heartbeat",
    "reset",
}


def decode_event(data):
    if len(data) > 8192:
        raise ValueError("event too large")
    return normalize_event(json.loads(data))


def normalize_event(obj):
    if not isinstance(obj, dict) or not isinstance(obj.get("event"), str) or obj["event"] not in KINDS:
        raise ValueError("unknown game event")
    if not isinstance(obj.get("game"), str) or not 1 <= len(obj["game"]) <= 80:
        raise ValueError("game identifier required")
    if not obj["game"].strip() or not isinstance(obj.get("weapon", ""), str):
        raise ValueError("invalid game or weapon")
    out = {"event": obj["event"], "game": obj["game"].strip(), "weapon": obj.get("weapon", "")[:40]}
    for key, default, lo, hi in [
        ("intensity", 0.5, 0, 1),
        ("draw", 0, 0, 1),
        ("rpm", 600, 60, 1800),
        ("aim", 0, 0, 1),
        ("duration_ms", 100, 10, 1000),
    ]:
        value = obj.get(key, default)
        if isinstance(value, bool):
            value = int(value)
        if not isinstance(value, (int, float)) or not lo <= value <= hi or not math.isfinite(value):
            raise ValueError(f"invalid {key}")
        out[key] = value
    out["firing"] = obj.get("firing") is True
    out["side"] = obj.get("side") if obj.get("side") in ("left", "right") else "both"
    return out


class SemanticEffects:
    TTL = 1.5

    def __init__(self):
        self.state = {}
        self.state_at = 0
        self.pulses = {}
        self.last_at = None
        self.game = None

    def accept(self, event, now):
        kind = event["event"]
        if kind == "heartbeat":
            return
        if kind == "reset":
            if event["game"] == self.game:
                self.__init__()
            return
        if self.game != event["game"] or self.last_at is None or now - self.last_at >= self.TTL:
            self.__init__()
        self.game = event["game"]
        self.last_at = now
        if self.game.casefold() in ("sts1", "sts2"):
            spire.accept(self.pulses, event, now)
            return
        if self.game.casefold() == "re4" and kind == "block" and self.state.get("event") != "block":
            # A parry flag may span several frames. Accent only its rising edge.
            self.pulses["guard"] = (event, now, now + 0.107)
        if kind == "bow_cancel":
            self.state = {}
            self.pulses.pop("action", None)
        elif kind in ("state", "bow_draw", "charge", "block"):
            self.state = event
            self.state_at = now
            if kind == "bow_draw":
                self.pulses.pop("action", None)
        else:
            # A footstep or impact must not cut short a shot on the same frame.
            layer = (
                "impact"
                if kind in ("damage", "impact")
                else "motion"
                if kind in ("footstep", "gallop")
                else "action"
            )
            self.pulses[layer] = (event, now, now + event["duration_ms"] / 1000)
            if kind == "bow_release":
                self.state = {}

    def active(self, now):
        return bool(
            (self.state and now - self.state_at < self.TTL)
            or any(now < end for _, _, end in self.pulses.values())
        )

    def snapshot(self, now):
        active = self.active(now)
        state = self.state if active and now - self.state_at < self.TTL else {}
        kind = next(
            (
                self.pulses[name][0]["event"]
                for name in (
                    spire.LAYERS if self.game in ("sts1", "sts2") else ("action", "impact", "motion")
                )
                if name in self.pulses and self.pulses[name][2] > now
            ),
            state.get("event"),
        )
        return {"game": self.game if active else None, "kind": kind, "state": dict(state)}

    def render(self, now):
        if self.last_at is None or now - self.last_at >= self.TTL:
            return None
        s = self.state if now - self.state_at < self.TTL else {}
        if self.game.casefold() == "hollowknight":
            return render_hollow(s, self.pulses, now)
        if self.game.casefold() in ("sts1", "sts2"):
            return spire.render(self.game.casefold(), self.pulses, now)
        is_re4 = self.game.casefold() == "re4"
        game = {
            "rdr2": "荒野大镖客 2",
            "cs2": "反恐精英 2",
            "ror2": "雨中冒险 2",
            "re4": "生化危机 4",
        }.get(self.game.casefold(), self.game)
        fx = Effect(label=f"{game} · 等待动作", source="events")
        kind = s.get("event")
        item = s.get("weapon", "").lower()
        if kind in ("bow_draw", "charge") or item == "bow":
            draw = s.get("draw", 0)
            fx.right = bow(1, 7, 1 + round(draw * 4), 3)
            fx.left = feedback(1, 1 + round(s.get("aim", 0) * 2)) if s.get("aim") else OFF
            fx.label = f"{game} · {'蓄力' if kind == 'charge' else '拉弓'} {draw:.0%}"
            if draw > 0.95:
                fx.amplitude_r = 0.035 + 0.025 * math.sin(now * math.tau * 6)
                fx.frequency_r = 90
        elif kind == "block" and is_re4:
            # Knife guards use a shoulder button. Leave both triggers free.
            fx.label = f"{game} · 招架"
        elif kind == "block":
            fx.left = feedback(2, 1 + round(s["intensity"] * 3))
            fx.label = f"{game} · 格挡"
        elif item and item not in ("none", "unarmed"):
            names = {
                "shotgun": "霰弹枪",
                "rifle": "步枪",
                "sniper": "狙击枪",
                "revolver": "左轮手枪",
                "pistol": "手枪",
                "repeater": "连发步枪",
                "gun": "枪械",
                "smg": "冲锋枪",
            }
            strength = (
                4
                if item in ("shotgun", "rifle", "sniper")
                else 3
                if item in ("revolver", "repeater")
                else 2
            )
            fx.right = weapon(3, 6, strength) if not is_re4 or s.get("aim") else OFF
            fx.left = feedback(1, 2) if s.get("aim") else OFF
            fx.label = f"{game} · {names.get(item, item)}"
            if s.get("firing") and now - self.state_at < 0.32:
                fx.right = vibration(2, strength, round(s["rpm"] / 60))
                fx.amplitude_r = 0.14
                fx.frequency_r = 100
        guard = self.pulses.get("guard")
        if is_re4 and guard and now < guard[2]:
            u = max(0, now - guard[1]) / 0.107
            fx.amplitude_l = guard[0]["intensity"] * 0.49 * math.exp(-u * 4.3)
            fx.frequency_l = 192 - 65 * u
            fx.label = f"{game} · 招架"
        names = {
            "fire": "开火",
            "bow_release": "放箭",
            "reload": "换弹",
            "damage": "受击",
            "impact": "碰撞",
            "footstep": "脚步",
            "melee": "挥击",
            "gallop": "马蹄",
        }
        for layer in ("motion", "impact", "action"):
            pulse = self.pulses.get(layer)
            if not pulse or now >= pulse[2]:
                continue
            e, start, end = pulse
            kind = e["event"]
            u = max(0.0, (now - start) / (end - start))
            a = e["intensity"]
            strength = 1 + round(a * 4)
            left_signal = right_signal = 0.0
            if kind == "fire":
                fx.right = vibration(2, strength, 25) if a else OFF
                envelope = a * (0.24 + 0.76 * math.exp(-u * 3.2))
                left_signal, right_signal = envelope * 0.25, envelope * 0.70
                fx.frequency_r = 115 + 55 * (1 - u)
            elif kind == "bow_release":
                fx.right = OFF
                right_signal = a * 0.6 * math.exp(-u * 2.5)
                left_signal = right_signal * 0.3
                fx.frequency_r = 165 - 55 * u
            elif kind == "reload":
                fx.right = OFF
                right_signal = 0.33 * a * max(math.exp(-u * 8), 0.8 * math.exp(-abs(u - 0.65) * 16))
            elif kind == "melee":
                fx.right = feedback(2, strength) if u < 0.35 else OFF
                right_signal = 0.36 * a * math.sin(math.pi * u)
                left_signal = right_signal * 0.54
            elif kind in ("damage", "impact"):
                left_signal = right_signal = a * 0.65 * math.exp(-u * 2.0)
                fx.frequency_l = 55
                fx.frequency_r = 95
            else:
                left_signal = a * (0.21 if kind == "gallop" else 0.12) * math.exp(-u * 2.5)
                right_signal = left_signal * 0.68
            side = e.get("side")
            if side == "left":
                left_signal, right_signal = max(left_signal, right_signal), 0
            if side == "right":
                left_signal, right_signal = 0, max(left_signal, right_signal)
            fx.amplitude_l = max(fx.amplitude_l, left_signal)
            fx.amplitude_r = max(fx.amplitude_r, right_signal)
            fx.label = f"{game} · {names[kind]}"
        return fx


class DsxState:
    def __init__(self):
        self.effect = Effect(source="dsx", label="DSX 模组")
        self.at = 0
        self.rejected = 0
        self.thresholds = {}
        self.mic = 0
        self.leds = 4
        self.rumble_until = 0
        self.preset = None

    def accept(self, data, now):
        if len(data) > 65507:
            raise ValueError("packet too large")
        obj = json.loads(data)
        if not isinstance(obj, dict):
            raise ValueError("expected object")
        obj = {k.lower(): v for k, v in obj.items()}
        instructions = obj.get("instructions")
        if not isinstance(instructions, list) or len(instructions) > 128:
            raise ValueError("instructions required")
        if self.at and now - self.at >= 3:
            keep = self.preset
            self.clear()
            if keep and keep.end > now:
                self.preset = keep
        rejected = 0
        accepted = 0
        for inst in instructions:
            try:
                if not isinstance(inst, dict):
                    raise ValueError("bad instruction")
                inst = {k.lower(): v for k, v in inst.items()}
                kind = inst["type"]
                p = inst.get("parameters", [])
                if not isinstance(p, list) or len(p) > 64 or type(kind) is not int:
                    raise ValueError("bad instruction")
                if kind == 0:
                    accepted += 1
                    continue
                if not p or type(p[0]) is not int or p[0] not in (-1, 0):
                    raise ValueError("no such controller")
                if kind == 10:
                    # An actuator burst has its own lifetime. Neither a burst nor
                    # its stop message may renew an existing trigger setting.
                    self.preset = grip_preset.from_parameters(p, now)
                    accepted += 1
                    continue
                if any(type(x) not in (int, float, bool) or not math.isfinite(x) for x in p):
                    raise ValueError("invalid parameter")
                p = [int(x) for x in p]
                if kind == 1:
                    effect = dsx_trigger(p[2], p[3:])
                    if p[1] == 1:
                        self.effect.left = effect
                    elif p[1] == 2:
                        self.effect.right = effect
                    else:
                        raise ValueError("invalid trigger side")
                    self.effect.label = f"DSX 模组 · {'L2' if p[1] == 1 else 'R2'} / 模式 {p[2]}"
                elif kind == 2:
                    if len(p) < 4:
                        raise ValueError("RGB required")
                    factor = clamp(p[4]) / 255 if len(p) > 4 else 1
                    self.effect.color = tuple(round(clamp(c) * factor) for c in p[1:4])
                elif kind == 3:
                    if len(p) < 6:
                        raise ValueError("five LEDs required")
                    self.leds = sum((1 << i) for i, v in enumerate(p[1:6]) if v)
                elif kind == 4:
                    if len(p) < 3 or p[1] not in (0, 1, 2):
                        raise ValueError("bad threshold")
                    if p[1] == 0:
                        self.thresholds = {}
                    else:
                        self.thresholds[p[1]] = clamp(p[2])
                elif kind == 5:
                    self.mic = {0: 1, 1: 2, 2: 0}[p[1]]
                elif kind == 6:
                    self.leds = [4, 10, 21, 27, 31, 0][p[1]] if 0 <= p[1] <= 5 else 0
                elif kind == 7:
                    self.clear()
                elif kind == 9:
                    if len(p) < 3 or not all(0 <= x <= 255 for x in p[1:3]):
                        raise ValueError("bad rumble")
                    self.effect.amplitude_l = p[1] / 255 * 0.65
                    self.effect.amplitude_r = p[2] / 255 * 0.65
                    self.rumble_until = now + clamp(p[3] if len(p) > 3 else 1000, 1, 5000) / 1000
                else:
                    raise ValueError("instruction not supported")
                if kind != 7:
                    self.at = now
                accepted += 1
            except (ValueError, IndexError, KeyError, TypeError, OverflowError):
                rejected += 1
        self.rejected += rejected
        return accepted, rejected

    def clear(self):
        rejected = self.rejected
        self.__init__()
        self.rejected = rejected

    def render(self, now):
        regular = self.at and now - self.at < 3
        if self.preset and now >= self.preset.end:
            self.preset = None
        if not regular and not self.preset:
            return None
        fx = replace(self.effect) if regular else Effect(source="dsx")
        if now >= self.rumble_until:
            fx.amplitude_l = fx.amplitude_r = 0
        if self.preset:
            fx.extra = {"grip_preset": self.preset}
            fx.amplitude_l = fx.amplitude_r = self.preset.amplitude
            fx.label = "DSX 触觉 · " + self.preset.name
        return fx
