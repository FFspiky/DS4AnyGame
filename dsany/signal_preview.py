"""Short synthetic demos of the same mappings used by the four readers.

No game, window, player settings, telemetry state or file reader is touched.
"""

from pathlib import Path

from .game_signals import TITLES, Session, Target
from .generic import Motor
from .telemetry import Effect

LABELS = {
    "demo_sekiro": "自身架势上升 · 生命减少",
    "demo_eldenring": "右手弓阻力 · 精力与专注消耗",
    "demo_wukong": "棍势升层 · 蓄力转重棍",
    "demo_titanfall2": "铁驭射击 · 泰坦射击",
    "demo_sekiro_combat": "格挡 · 弹开 · 架势崩溃 · 忍杀",
    "demo_sekiro_extra": "强敌架势上涨 · 掉血 · 忍杀标记减少",
    "demo_eldenring_extra": "精确瞄准 · 两格弹药依次减少",
    "demo_wukong_extra": "精准闪避 · 劈棍识破 · 戳棍退寸",
    "demo_titanfall2_extra": "泰坦护盾受损 · 耗尽 · 濒毁",
}
_IDS = {tag: app for app, tag in TITLES.items()}
_REST = (Motor(), Motor())


def render(kind, age):
    tag = kind.removeprefix("demo_").removesuffix("_extra").removesuffix("_combat")
    # A disposable rendering context, with reading disabled. No input is sent.
    session = Session(Target(_IDS[tag], tag, Path(), False))
    session.expires = 1.5
    session.state = {"event": "state"}
    if kind == "demo_sekiro_combat":
        pulses = [
            ("wolf_guard", 0.13),
            ("wolf_deflect", 0.43),
            ("wolf_break", 0.76),
            ("wolf_deathblow", 1.13),
        ]
    elif kind == "demo_sekiro_extra":
        pulses = [("bar_enemy_posture", 0.20), ("bar_enemy_hp", 0.61), ("fewer_markers", 1.09)]
    elif kind == "demo_eldenring_extra":
        session.state["reticle"] = 0.08 <= age < 1.30
        pulses = [("ammo_1", 0.46), ("ammo_2", 1.08)]
    elif kind == "demo_wukong_extra":
        pulses = [("precise_dodge", 0.21), ("smash_counter", 0.58), ("retreat_counter", 1.10)]
    elif kind == "demo_titanfall2_extra":
        session.state.update(role="titan", weapon="unarmed")
        pulses = [("shield_loss", 0.19), ("shield_empty", 0.54), ("doomed", 1.00)]
    elif tag == "sekiro":
        pulses = [("bar_posture", 0.22), ("bar_posture", 0.56), ("bar_hp", 1.06)]
    elif tag == "eldenring":
        if age < 1.32:
            session.equipped = {"right": "bow"}
        pulses = [("bar_stamina", 0.32), ("bar_fp", 0.68), ("bar_hp", 1.06)]
    elif tag == "wukong":
        if age < 1.10:
            session.state.update(event="charge", focus_level=int(age / 0.36), draw=age / 1.10)
        pulses = [("focus", 0.36), ("focus", 0.72), ("charged_heavy", 1.10)]
    else:
        titan = age >= 0.77
        session.state.update(
            role="titan" if titan else "pilot",
            weapon="mp_titanweapon_40mm" if titan else "mp_weapon_car",
            aim=0,
            melee_active=False,
            reloading=False,
        )
        pulses = [
            ("pilot_fire", 0.20),
            ("pilot_fire", 0.35),
            ("pilot_fire", 0.50),
            ("titan", 0.77),
            ("titan_fire", 1.17),
        ]
    for name, start in pulses:
        if age >= start:
            session._cue(name, start, 0.76 if name == "pilot_fire" else 1)
    effect = session.render(age, _REST) or Effect()
    effect.source = "test"
    effect.label = "模拟演示 · " + LABELS[kind]
    return effect
