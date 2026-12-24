"""Elden Ring actuator mapping. No input remapping or synthetic success events."""

from .elden_combat import BOWS, CROSSBOWS, HEAVY, LIGHT, NAMES, SHIELDS
from .protocol import OFF, feedback, vibration, weapon, zoned

# Label, duration in seconds, left amplitude/Hz, right amplitude/Hz.
CUES = {
    "er_feint": ("蓄力转变招", 0.082, 0.25, 133, 0.21, 171),
    "er_landing": ("跳跃重击落地动作", 0.138, 0.53, 54, 0.47, 79),
    "er_fp": ("专注消耗", 0.073, 0.04, 96, 0.25, 163),
    "er_stamina": ("精力消耗", 0.062, 0.18, 81, 0.06, 117),
    "er_light": ("轻攻击动作", 0.055, 0.05, 92, 0.20, 148),
    "er_swing": ("重击挥出动作", 0.091, 0.14, 68, 0.37, 113),
    "er_release": ("蓄力转重击挥出", 0.122, 0.26, 54, 0.61, 93),
    "er_interrupt": ("重击转闪避或受击", 0.052, 0.11, 135, 0.08, 163),
    "er_lower": ("拉弓转闪避或受击", 0.055, 0.12, 116, 0.06, 183),
    "er_block": ("格挡受力动作", 0.105, 0.65, 76, 0.19, 114),
    "er_just": ("精确防御受力动作", 0.089, 0.68, 163, 0.38, 198),
    "er_break": ("防御崩溃动作", 0.204, 0.77, 41, 0.50, 72),
    "er_parry": ("盾反起手", 0.065, 0.26, 123, 0.08, 150),
    "er_deflected": ("盾反后目标出现被弹开动作", 0.114, 0.72, 166, 0.64, 202),
    "er_counter": ("防御反击动作", 0.122, 0.32, 85, 0.50, 116),
    "er_shot": ("弓弩发射动作", 0.052, 0.06, 123, 0.18, 158),
    "er_arrow": ("出现玩家箭矢", 0.096, 0.17, 102, 0.53, 172),
    "er_reload": ("弩装填动作", 0.11, 0.14, 93, 0.33, 120),
    "er_empty": ("弩空发动作", 0.043, 0.02, 110, 0.13, 211),
    "er_source": ("目标失血 · 来源转为玩家", 0.116, 0.34, 62, 0.72, 104),
    "er_contact": ("出招后目标受击记录更新", 0.089, 0.18, 89, 0.44, 141),
    "er_loss": ("锁定目标失血 · 归因不明", 0.049, 0.02, 106, 0.09, 164),
    "er_hurt": ("自身失血 · 受击记录更新", 0.181, 0.70, 44, 0.38, 70),
    "er_hp": ("自身失血 · 原因不明", 0.089, 0.28, 65, 0.12, 103),
}


def arm(fx, s):
    if not s["alive"]:
        return True
    left, right = s["left"], s["right"]
    phase = s["phase"]
    both = s["style"] in (2, 3)
    fx.label = NAMES.get(right, NAMES.get(left, "离线动作"))
    if left in SHIELDS and not both:
        fx.left = feedback(4, 1 if left == 65 else 2)
    if right in CROSSBOWS:
        fx.right = weapon(3, 7, 4 if right == 56 else 3)
    elif right in NAMES and right not in BOWS | SHIELDS:
        weight = 1 if right in LIGHT | {57, 61, 87} else 3 if right in HEAVY else 2
        fx.right = zoned([0, 0, 0, 0, 1, 1, weight, weight, weight, weight])
    if s["guard"]:
        hand = right if s["guard_right"] else left
        level = {65: 2, 67: 3, 69: 4}.get(hand, 2)
        # L1 itself has no actuator. L2 is the guard-side tactile indicator.
        fx.left = feedback(2, level)
        fx.label = "防御姿态"
    if phase == "charge":
        peak = 7 if right in HEAVY else 4 if right in LIGHT else 6
        n = min(peak, 2 + round((peak - 2) * s["progress"]))
        fx.right = zoned([0, 1, 1, 2, 2, max(2, n - 2), max(2, n - 1), n, n, n])
        fx.label = "重击蓄力动作"
    elif phase in ("draw", "hold"):
        limit = 7 if 53 in (left, right) else 5 if 50 in (left, right) else 6
        n = 2 + round((limit - 2) * s["progress"])
        fx.right = zoned([0, 0, 1, 1, 2, 2, max(2, n - 1), n, n, n])
        fx.label = "开弓保持" if phase == "hold" else "拉弓动作"
    # While combat observations are valid, suppress button-based hit guesses.
    return True


def transient(fx, s, name, age):
    if not s["alive"]:
        fx.left = fx.right = OFF
    elif name in ("er_break", "er_parry") and age < 0.060:
        fx.left = OFF
    elif name in ("er_block", "er_just", "er_deflected") and age < 0.049:
        fx.left = vibration(2, 4, 32 if name == "er_block" else 44)
    elif (
        name
        in (
            "er_interrupt",
            "er_feint",
            "er_landing",
            "er_lower",
            "er_shot",
            "er_arrow",
            "er_release",
            "er_swing",
            "er_empty",
        )
        and age < 0.066
        and not s["phase"]
    ):
        fx.right = OFF
