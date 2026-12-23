"""Effects driven only by scalar events from the Hollow Knight Modding API."""

import math

from .protocol import OFF, feedback, zoned
from .telemetry import Effect

ACTIONS = {
    "nail": "挥击",
    "nail_up": "上劈",
    "nail_down": "下劈",
    "nail_art": "骨钉技蓄力",
    "focus": "聚集",
    "nail_contact": "骨钉命中",
    "soft_terrain": "划过软地面",
    "terrain": "击墙",
    "grass": "割草",
    "projectile_contact": "弹开投射物",
    "soul_hit": "吸取灵魂",
    "focus_heal": "恢复生命",
    "parry": "格挡",
    "baldur_shell": "巴德尔之壳",
    "masks": "受击",
    "dash": "冲刺",
    "back_dash": "后撤",
    "shadow_dash": "暗影冲刺",
    "crystal_dash": "超级冲刺",
    "crystal_glide": "水晶滑行",
    "jump": "起跳",
    "wall_jump": "蹬墙跳",
    "wings": "二段跳",
    "spring": "弹起",
    "bounce": "反弹",
    "land": "落地",
    "hard_land": "重落地",
    "spell_quake": "下砸",
    "quake_land": "下砸落地",
    "spell_recoil": "法术反冲",
    "spell": "施法",
}


def render_hollow(state, pulses, now):
    fx = Effect(label="空洞骑士 · 等待动作", source="events")
    action = state.get("weapon", "")
    if state.get("event") == "charge":
        draw = state.get("draw", 0)
        force = 1 + round(draw * (4 if action == "nail_art" else 2))
        fx.right = zoned([0, 0, 1, 1, *([force] * 6)])
        fx.label = f"空洞骑士 · {ACTIONS.get(action, '蓄力')} {draw:.0%}"
        if draw >= 0.99 and action == "nail_art":
            fx.amplitude_r = 0.032 * (0.55 + 0.45 * math.cos(now * math.tau * 5))
            fx.frequency_r = 138
    elif state.get("event") == "block":
        fx.left = feedback(2, 4 if action == "parry" else 3)
        fx.label = "空洞骑士 · " + ACTIONS.get(action, "格挡")
    # A narrow cut, a light movement and a heavier contact may occur together.
    for layer in ("motion", "action", "impact"):
        packet = pulses.get(layer)
        if not packet:
            continue
        event, start, end = packet
        if not start <= now < end:
            continue
        u = (now - start) / (end - start)
        power = event["intensity"]
        kind = event["event"]
        key = event["weapon"]
        left, right = 0.0, 0.0
        freq_l, freq_r = 65, 112
        if kind == "damage":
            left = power * 0.59 * math.exp(-3 * u)
            right = power * 0.38 * math.exp(-5 * u)
            freq_l, freq_r = 50, 87
        elif kind == "melee":
            wave = math.sin(math.pi * u)
            left, right = power * 0.13 * wave, power * 0.31 * wave
            freq_l, freq_r = 88 + 42 * u, 128 + 68 * u
            if key == "nail_down":
                left, right = right, left
            if u < 0.23 and not state.get("event") == "charge":
                fx.right = feedback(2, 2)
        elif kind == "fire":
            fx.right = OFF
            low = key == "spell_quake"
            left = power * (0.33 if low else 0.16) * math.exp(-2.6 * u)
            right = power * 0.43 * math.exp(-2 * u)
            freq_l, freq_r = (48, 82) if low else (90 + 40 * u, 178 - 78 * u)
        elif kind == "footstep":
            if "dash" in key or key == "crystal_glide":
                speed = 0.07 if key == "crystal_glide" else 0.27
                left = right = power * speed * math.sin(math.pi * u)
                freq_l = freq_r = 154 - 86 * u if key == "shadow_dash" else 74 + 77 * u
            else:
                left = power * 0.19 * math.exp(-3.5 * u)
                right = left * 0.66
                freq_l, freq_r = (59, 91) if key in ("land", "bounce") else (90, 163)
        elif key in ("parry", "baldur_shell"):
            left = power * 0.48 * math.exp(-3 * u)
            right = left * 0.55
            freq_l, freq_r = 120, 165
        elif key == "focus_heal":
            left = power * 0.26 * math.sin(math.pi * u)
            freq_l = 80 + 110 * u
        elif key in ("hard_land", "quake_land"):
            left = power * 0.57 * math.exp(-3 * u)
            right = left * 0.77
            freq_l, freq_r = 44, 75
        else:
            left = power * 0.30 * math.exp(-4 * u)
            right = power * 0.48 * math.exp(-4.5 * u)
            freq_l, freq_r = 86, 186 if key in ("grass", "terrain", "soft_terrain") else 132
        if event["side"] == "left":
            left, right = max(left, right), 0
        if event["side"] == "right":
            left, right = 0, max(left, right)
        if left > fx.amplitude_l:
            fx.amplitude_l, fx.frequency_l = left, freq_l
        if right > fx.amplitude_r:
            fx.amplitude_r, fx.frequency_r = right, freq_r
        fx.label = "空洞骑士 · " + ACTIONS.get(key, "动作")
    return fx
