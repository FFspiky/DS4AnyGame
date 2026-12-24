"""Title-specific shaping for real XInput commands with no semantic source.

Only attenuate or accent an existing motor envelope. A button may colour an
impact, but cannot generate one. Never claim a hit, a shot or a game event.
"""

import math
from dataclasses import dataclass

from .protocol import OFF, feedback, vibration


@dataclass(frozen=True)
class Tune:
    name: str
    description: str
    bass: int
    treble: int
    decay: float
    sustain: float
    kind: str = "grips"


TITLES = {}


def _register(tune, *games):
    for game in games:
        TITLES[game] = tune


_register(
    Tune(
        "刀锋",
        "L1 按住时缩短碰撞尾音，突出右侧清脆的冲击。两个扳机保持自由。",
        64,
        161,
        0.066,
        0.21,
        "clash",
    ),
    814380,
)
_register(
    Tune(
        "重击",
        "联机增强可叠加蓄力与松手反馈。关闭增强后保留低频冲击，按住 R2 时随震动短促回弹。",
        42,
        106,
        0.19,
        0.44,
        "heavy",
    ),
    1245620,
)
_register(
    Tune(
        "棍势",
        "保留左侧低频重量，右侧快速收尾。连续冲击之间留出间隔，扳机保持自由。",
        53,
        135,
        0.11,
        0.26,
        "staff",
    ),
    2358720,
)
_register(
    Tune(
        "快速射击",
        "R2 扣下时，震动突增会带来短促回弹。L2 不跟着震动，持续震动逐渐减弱。",
        58,
        151,
        0.083,
        0.34,
        "rapid",
    ),
    1237970,
    632360,
)
_register(
    Tune(
        "稳枪",
        "同时按住 L2 和 R2 时，以游戏震动的起点触发 R2 回弹。单独瞄准时不加阻力。",
        48,
        128,
        0.125,
        0.33,
        "aim",
    ),
    2050650,
    1174180,
)
_register(
    Tune(
        "双人冒险",
        "突出短促冲击，减轻持续震动。只有正在扣动的扳机会随震动突增轻弹一下。",
        62,
        132,
        0.12,
        0.38,
        "coop",
    ),
    1426210,
    2001120,
)
_register(
    Tune(
        "绳结",
        "收紧连接线或抛出毛线时，扳机在游戏震动突增时出现短暂张力，松开即解除。",
        71,
        142,
        0.092,
        0.24,
        "yarn",
    ),
    1225570,
)
_register(
    Tune("落地", "加强低频起点并迅速收尾。保留左右差异，不给扳机增加阻力。", 47, 119, 0.12, 0.25),
    2567870,
)
_register(
    Tune(
        "轻触",
        "只将游戏发来的震动转换成轻量的双侧触觉，不根据菜单按键猜测动作。",
        75,
        148,
        0.067,
        0.19,
        "light",
    ),
    1687950,
    646570,
    2868840,
    246420,
)
_register(
    Tune("短刃", "保留短震的起点，快速削弱残余震动。两侧扳机保持自由。", 69, 158, 0.072, 0.23),
    367520,
)


def describe(game_id):
    tune = TITLES.get(game_id)
    if tune is None:
        return None
    return {"name": tune.name, "description": tune.description}


def shape(tune, fx, motors, inputs, pulses, forces, now):
    # Each channel uses its own clock. Identical repeated motor commands
    # cannot retrigger the transient and one motor never wakes the other.
    clash = tune.kind == "clash" and bool(inputs.get("b1", 0) & 1)
    left, right = motors
    for index, (motor, side, base) in enumerate(((left, "l", tune.bass), (right, "r", tune.treble))):
        age = max(0.0, now - motor.onset)
        decay = tune.decay * (0.58 if clash or (tune.kind == "staff" and index) else 1)
        edge = math.exp(-age / decay)
        peak = 0.65 if tune.kind == "light" else 1.06 + 0.11 * motor.peak
        gain = tune.sustain + (peak - tune.sustain) * edge
        amplitude = getattr(fx, "amplitude_" + side)
        setattr(fx, "amplitude_" + side, min(0.78, amplitude * gain))
        pitch = base + (14 if not index else 26) * edge + 9 * motor.value
        if clash and index:
            pitch += 22
        setattr(fx, "frequency_" + side, pitch)

    l2, r2 = inputs.get("l2", 0), inputs.get("r2", 0)
    fx.left = fx.right = OFF
    if tune.kind == "coop":
        if pulses[0] and l2 >= 53:
            fx.left = vibration(2, 1, 15)
        if pulses[1] and r2 >= 53:
            fx.right = vibration(2, 1, 21)
    elif tune.kind == "yarn":
        if pulses[0] and l2 >= 53:
            fx.left = feedback(1, min(2, forces[0]))
        if pulses[1] and r2 >= 53:
            fx.right = feedback(2, min(2, forces[1]))
    elif pulses[1] and r2 >= 53:
        if tune.kind == "rapid":
            fx.right = vibration(2, min(3, forces[1]), 30)
        elif tune.kind == "aim" and l2 >= 60:
            fx.right = vibration(2, min(4, forces[1] + 1), 23)
        elif tune.kind == "heavy":
            fx.right = vibration(2, min(3, forces[1], 1 + r2 // 96), 16)
    if fx.source == "rumble" or fx.left != OFF or fx.right != OFF:
        fx.source = "rumble"
        fx.label = "Xbox 震动 · " + tune.name
