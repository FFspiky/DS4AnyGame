"""Short opt-in previews. No simulated input is sent to any game."""

import math

from .protocol import bow, feedback, vibration, weapon, zoned
from .telemetry import (
    BRAKE_PEDAL,
    DEFAULT_SHIFT_GRIP,
    DEFAULT_SHIFT_MODE,
    GAS_PEDAL,
    KICK_THROTTLE,
    Effect,
    shift_impulse,
    shift_pedals,
)

LABELS = {
    "left": "左扳机阻力",
    "right": "右扳机击发",
    "bow": "弓弦张力",
    "recoil": "连发后坐力",
    "haptic_left": "左握把",
    "haptic_right": "右握把",
    "shift": "加速与换挡",
    "shift_r2": "满油门 R2 对比",
    "brake": "重刹打滑",
    "road": "左右路肩",
    "charge": "蓄力释放",
    "reload": "换弹",
    "damage": "受击",
}
DURATION = 1.5
SHIFT_TESTS = ("shift", "shift_r2")
SHIFT_PERIOD = 0.72
SHIFT_AT = 0.55


def preview(
    kind,
    age,
    *,
    shift_mode=DEFAULT_SHIFT_MODE,
    shift_strength=1.0,
    shift_grip=DEFAULT_SHIFT_GRIP,
    pedals=None,
    kick_back=None,
):
    fx = Effect(label="测试 · " + LABELS[kind], source="test")
    if kind == "left":
        fx.left = feedback(1, 2)
    elif kind == "right":
        fx.right = weapon(3, 6, 2)
    elif kind in ("bow", "charge"):
        draw = min(1, age / 1.05)
        if age < 1.2:
            fx.right = bow(1, 7, 1 + round(draw * 3), 3)
            if kind == "charge":
                fx.amplitude_r = 0.15 * draw
                fx.frequency_r = 65 + 85 * draw
        else:
            fx.amplitude_r = 0.4 * math.exp(-(age - 1.2) / 0.067)
            fx.amplitude_l = fx.amplitude_r * 0.4
    elif kind == "recoil":
        fx.right = vibration(2, 2, 18)
        fx.amplitude_r = 0.33 * math.exp(-(age % 0.135) / 0.046)
        fx.amplitude_l = fx.amplitude_r * 0.36
    elif kind == "haptic_left":
        fx.amplitude_l = 0.25
        fx.frequency_l = 80
    elif kind == "haptic_right":
        fx.amplitude_r = 0.25
        fx.frequency_r = 150
    elif kind == "brake":
        fx.left = zoned([0, 0, 1, 1, 2, 2, 3, 3, 4, 5]) if age < 0.63 else vibration(2, 3, 12)
        if age > 0.63:
            fx.amplitude_l = 0.14 * math.exp(-(age % 0.086) / 0.034)
    elif kind in SHIFT_TESTS:
        step = age % SHIFT_PERIOD
        if kind == "shift_r2":
            # An identical simulated full-throttle upshift twice, holding
            # everything but R2 silent. Do not let finger movement bias A/B.
            mode = "adaptive" if age < SHIFT_PERIOD else "kick"
            _, fx.right = shift_pedals(
                BRAKE_PEDAL,
                GAS_PEDAL,
                0,
                1,
                mode,
                shift_strength,
                step,
                SHIFT_AT,
                kick_back=True,
            )
            return fx
        # Only the preview uses live trigger travel. In-game pedal depth
        # always comes from the car, including with nonstandard bindings.
        pedals = pedals or {}
        gas = pedals.get("r2", 0) / 255
        fx.left, fx.right = shift_pedals(
            BRAKE_PEDAL,
            GAS_PEDAL,
            pedals.get("l2", 0) / 255,
            gas,
            shift_mode,
            shift_strength,
            step,
            SHIFT_AT,
            kick_back=gas >= KICK_THROTTLE if kick_back is None else kick_back,
        )
        if step < SHIFT_AT:
            fx.amplitude_r = 0.035 * step
            fx.amplitude_l = fx.amplitude_r * 0.6
        else:
            fx.amplitude_r = shift_impulse(step - SHIFT_AT, shift_mode, shift_grip)
            fx.amplitude_l = fx.amplitude_r * 0.65
        fx.frequency_r = 52 + step * 86
    elif kind == "road":
        bump = 0.28 * math.exp(-((age % 0.75) % 0.13) / 0.052)
        if age < 0.75:
            fx.amplitude_l = bump
        else:
            fx.amplitude_r = bump
    elif kind == "reload":
        for start in (0.16, 0.83, 1.05):
            if 0 <= age - start < 0.14:
                fx.amplitude_r = 0.24 * math.exp(-(age - start) / 0.04)
    elif kind == "damage":
        fx.amplitude_l = 0.4 * math.exp(-age / 0.12)
        fx.amplitude_r = 0.34 * math.exp(-age / 0.16)
        fx.frequency_l = 47
    return fx
