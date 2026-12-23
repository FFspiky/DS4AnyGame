"""Distinct and finite grip gestures for the two Slay the Spire adapters."""

import math

from .telemetry import Effect

# The local adapters tag real card events in the existing weapon field. Never
# let a card tag pass through the gun renderer or latch a blocking trigger.
CUES = {
    "card_attack": ("出牌 · 攻击", "action", 87, 153, 0.74),
    "card_skill": ("出牌 · 技能", "action", 136, 187, 0.59),
    "card_power": ("出牌 · 能力", "action", 83, 152, 0.64),
    "card_other": ("出牌", "action", 110, 158, 0.54),
    "turn_player": ("我方回合", "motion", 108, 149, 0.49),
    "turn_enemy": ("敌方回合", "motion", 68, 112, 0.48),
    "block_gain": ("获得格挡", "guard", 117, 161, 0.55),
    "blocked": ("挡住伤害", "guard", 150, 189, 0.64),
    "hp_loss": ("失去生命", "impact", 48, 85, 0.79),
    "enemy_hit": ("击中敌人", "contact", 75, 151, 0.64),
    "victory": ("战斗胜利", "action", 93, 154, 0.63),
}
LAYERS = ("impact", "contact", "guard", "action", "motion")


def accept(pulses, event, now):
    if event["event"] == "state":
        pulses.pop("guard", None)
        return
    cue = CUES.get(event.get("weapon"))
    if cue:
        pulses[cue[1]] = (event, now, now + min(0.3, event["duration_ms"] / 1000))


def render(game, pulses, now):
    title = "杀戮尖塔 2" if game == "sts2" else "杀戮尖塔"
    fx = Effect(label=f"{title} · 等待出牌", source="events")
    label = None
    for layer in LAYERS:
        if layer not in pulses:
            continue
        packet, start, end = pulses[layer]
        if not start <= now < end:
            continue
        tag = packet["weapon"]
        name, _, bass, treble, weight = CUES[tag]
        u = (now - start) / (end - start)
        if tag in ("card_power", "victory", "block_gain"):
            # A second, softer step instead of a sustained motor tone.
            decay = max(math.exp(-u * 7), 0.65 * math.exp(-abs(u - 0.56) * 14))
        else:
            decay = math.exp(-u * (2.7 if tag == "hp_loss" else 4.3))
        level = weight * packet["intensity"] * decay
        side = packet.get("side", "both")
        if side != "right" and level > fx.amplitude_l:
            fx.amplitude_l, fx.frequency_l = level, bass + 9 * decay
        if side != "left" and level > fx.amplitude_r:
            fx.amplitude_r, fx.frequency_r = level, treble + 13 * decay
        label = label or name
    if label:
        fx.label = f"{title} · {label}"
    return fx
