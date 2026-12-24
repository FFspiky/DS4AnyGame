"""Title-bound game signals. File and HUD inputs never share a UDP namespace."""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from . import elden_feedback, elden_online, eldenring, hud, sekiro, titanfall2, wukong
from .equipment import CATEGORIES, resistance
from .protocol import OFF, feedback, vibration, weapon, zoned
from .telemetry import Effect

TITLES = {814380: "sekiro", 1245620: "eldenring", 2358720: "wukong", 1237970: "titanfall2"}
INFO = {
    "sekiro": (
        "弹开、格挡与忍杀",
        "有兼容的实时战斗记录时，按玩家的弹开、格挡、架势崩溃和忍杀动作反馈。也可单独识别敌我架势与生命条。",
        "仅限单人离线。动作标记无法保证每次判定。状态栏识别需要 16∶9 默认界面，不能单独确认招式。",
    ),
    "eldenring": (
        "可选画面与离线动作",
        "局部识别可补充三条状态栏、装备标注和弓弩瞄准。单人离线插件另行授权。",
        "画面识别需要 16∶9 默认界面。弹药减少不能证明命中。",
    ),
    "wukong": (
        "棍势与战斗状态",
        "单人离线脚本可报告棍势、部分蓄力和收招、识破与退寸标记、精准闪避标记、法术起手及目标失血。",
        "实验功能，需已有兼容的 UE4SS 环境。仅提供可选脚本。目标失血不一定来自玩家。",
    ),
    "titanfall2": (
        "铁驭与泰坦",
        "单人战役脚本可报告武器、瞄准、耗弹射击、换弹、近战、滑墙、隐身及泰坦护盾与濒毁状态。",
        "实验功能，仅限已有 Northstar 的离线原版战役。原版客户端和联机保留普通震动。",
    ),
}
SOURCES = {
    "wukong": "离线脚本 · UE4SS",
    "titanfall2": "离线战役 · Northstar",
    "sekiro": "前台状态栏 · 局部识别",
    "eldenring": "前台状态栏 · 局部识别",
}


def identify(game):
    if (
        not game
        or game.get("store") != "steam"
        or game.get("custom")
        or game.get("steam_id") != game.get("id")
    ):
        return None
    return TITLES.get(game["id"])


def _installation_id(game, root):
    if identify(game) not in hud.PLANS or not root or not Path(root).is_absolute():
        return None
    # A moved install needs fresh consent. Do not persist library paths in routing.json.
    raw = str(game["id"]) + "\n" + os.path.normcase(os.path.normpath(root))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def consent_id(game, root):
    # Expanding the visible regions needs new consent, while the old equipment
    # labels keep their installation identity. Do not persist the actual path.
    install = _installation_id(game, root)
    if install:
        scope = "player-boss-v2" if identify(game) == "sekiro" else "player-aim-ammo-v3-online"
        return hashlib.sha256((install + "\n" + scope).encode("ascii")).hexdigest()


def fight_consent(game, root):
    install = _installation_id(game, root)
    if install and identify(game) == "sekiro":
        return hashlib.sha256((install + "\ncombat-csv-v1").encode("ascii")).hexdigest()


def observer_consent(game, root):
    install = _installation_id(game, root)
    if install and identify(game) == "eldenring" and not str(root).startswith(("\\\\", "//")):
        return hashlib.sha256((install + "\ner-local-observer-v1").encode("ascii")).hexdigest()


def describe(game, root, consents, combat=None, observer=None):
    tag = identify(game)
    if not tag:
        return None
    title, description, notes = INFO[tag]
    token = consent_id(game, root)
    log_token = fight_consent(game, root)
    er_token = observer_consent(game, root)
    return dict(
        title=title,
        description=description,
        notes=notes,
        hud=bool(token),
        enabled=bool(token and consents.get(game["id"]) == token),
        combat=bool(log_token),
        combat_enabled=bool(log_token and log_token == combat),
        observer=bool(er_token),
        observer_enabled=bool(er_token and er_token == observer),
        equipment=tag == "eldenring",
        demo="demo_" + tag,
        guide=tag,
    )


@dataclass(frozen=True)
class Target:
    key: int
    tag: str
    root: Path
    enabled: bool
    equipment_id: str | None = None
    combat_log: Path | None = None
    allow_hud: bool = False
    observer: bool = False
    pad: tuple[str, str] | None = None


def target_for(game, root, consents, combat=None, runtime=None, observer=None, pad=None):
    tag = identify(game)
    if tag and root and Path(root).is_absolute() and not str(root).startswith(("\\\\", "//")):
        token = consent_id(game, root)
        enabled = tag not in hud.PLANS or bool(token and token == consents.get(game["id"]))
        log = None
        if runtime and combat and combat == fight_consent(game, root):
            log = Path(runtime) / sekiro.FILENAME
        er = bool(observer and observer == observer_consent(game, root))
        return Target(
            game["id"],
            tag,
            Path(root),
            enabled or log is not None or er,
            _installation_id(game, root) if tag == "eldenring" and enabled else None,
            log,
            enabled,
            er,
            pad if tag == "eldenring" and not er and pad and pad[0] != "off" else None,
        )
    return None


# duration, left level and Hz, right level and Hz. Transients decay to silence.
_CUES = {
    **elden_feedback.CUES,
    "bar_hp": ("生命条减少", 0.17, 0.65, 48, 0.42, 77),
    "bar_fp": ("专注条减少", 0.092, 0.06, 98, 0.34, 172),
    "bar_stamina": ("精力条减少", 0.074, 0.25, 86, 0.09, 124),
    "bar_posture": ("自身架势上升", 0.10, 0.52, 93, 0.30, 164),
    "bar_enemy_posture": ("强敌架势上升", 0.086, 0.12, 101, 0.47, 164),
    "bar_enemy_hp": ("强敌生命条减少", 0.104, 0.25, 69, 0.50, 108),
    "wolf_deflect": ("玩家弹开动作", 0.082, 0.50, 175, 0.80, 208),
    "wolf_guard": ("玩家格挡动作", 0.112, 0.54, 73, 0.23, 92),
    "wolf_break": ("自身架势崩溃动作", 0.218, 0.87, 42, 0.64, 65),
    "wolf_deathblow": ("忍杀动作", 0.239, 0.72, 54, 0.85, 97),
    "wolf_mikiri": ("识破动作", 0.129, 0.77, 66, 0.40, 98),
    "wolf_lightning": ("接雷后挥出", 0.187, 0.56, 144, 0.74, 180),
    "fewer_markers": ("强敌忍杀标记减少", 0.174, 0.73, 48, 0.63, 86),
    "ammo_1": ("第一格弹药减 1", 0.078, 0.12, 99, 0.39, 159),
    "ammo_2": ("第二格弹药减 1", 0.098, 0.19, 76, 0.48, 141),
    "focus": ("棍势升层", 0.094, 0.14, 92, 0.38, 168),
    "charged_heavy": ("蓄力转重棍收招", 0.188, 0.85, 44, 0.67, 98),
    "heavy_recovery": ("重棍收招", 0.148, 0.62, 50, 0.52, 91),
    "light_recovery": ("轻棍收招", 0.080, 0.21, 78, 0.39, 144),
    "spell": ("法术起手", 0.15, 0.31, 91, 0.48, 176),
    "locked_target_hp": ("锁定目标失血", 0.071, 0.12, 108, 0.31, 151),
    "see_through": ("识破或退寸标记", 0.123, 0.57, 95, 0.77, 172),
    "smash_counter": ("劈棍识破标记", 0.148, 0.52, 78, 0.77, 151),
    "retreat_counter": ("戳棍退寸标记", 0.121, 0.63, 112, 0.36, 161),
    "precise_dodge": ("精准闪避标记", 0.089, 0.32, 169, 0.12, 126),
    "damage": ("自身失血", 0.173, 0.64, 45, 0.48, 82),
    "pilot": ("铁驭控制", 0.126, 0.26, 75, 0.42, 120),
    "titan": ("泰坦控制", 0.223, 0.72, 39, 0.55, 62),
    "pilot_fire": ("铁驭开火", 0.076, 0.28, 69, 0.56, 139),
    "heavy_fire": ("重武器开火", 0.136, 0.56, 54, 0.67, 110),
    "titan_fire": ("泰坦开火", 0.152, 0.74, 43, 0.57, 89),
    "reload": ("开始换弹", 0.176, 0.32, 108, 0.38, 145),
    "pilot_melee": ("铁驭近战", 0.124, 0.31, 62, 0.47, 89),
    "titan_melee": ("泰坦近战", 0.195, 0.73, 42, 0.62, 71),
    "wall_run": ("开始滑墙", 0.076, 0.24, 112, 0.12, 154),
    "cloak": ("进入隐身", 0.105, 0.12, 96, 0.24, 177),
    "shield_loss": ("泰坦护盾减少", 0.094, 0.24, 96, 0.44, 166),
    "shield_empty": ("泰坦护盾耗尽", 0.168, 0.48, 77, 0.68, 134),
    "doomed": ("泰坦进入濒毁", 0.285, 0.76, 39, 0.56, 63),
}
# A weapon class is used only after an explicit single-player weapon sample.
_HEAVY = frozenset(
    (
        "mp_weapon_mastiff",
        "mp_weapon_shotgun",
        "mp_weapon_sniper",
        "mp_weapon_dmr",
        "mp_weapon_doubletake",
        "mp_weapon_epg",
        "mp_weapon_rocket_launcher",
        "mp_weapon_smr",
        "mp_weapon_mgl",
        "mp_weapon_lstar",
        "mp_weapon_defender",
    )
)
_LIGHT = frozenset(
    (
        "mp_weapon_car",
        "mp_weapon_r97",
        "mp_weapon_alternator",
        "mp_weapon_hemlok_smg",
        "mp_weapon_semipistol",
        "mp_weapon_autopistol",
    )
)


class Reception:
    """Per-title counts for this run only. No sample contents, paths or timestamps."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.frames = 0
        self.changes = {}
        self.seen = {}

    def observe(self, event):
        self.frames += event.get("frames", 1) if event.get("fight_log") else 1
        if event["event"] == "charge":
            self.seen["棍势蓄力"] = None
        if event.get("fight_log"):
            self.seen["玩家战斗记录"] = None
        if event.get("er_live"):
            self.seen["离线动作帧"] = None
            if event.get("left") or event.get("right"):
                self.seen["武器参数与持法"] = None
            if event.get("guard"):
                self.seen["防御姿态"] = None
            phase = event.get("phase")
            if phase in ("charge", "draw", "hold"):
                self.seen[{"charge": "重击蓄力阶段", "draw": "拉弓动作", "hold": "开弓保持"}[phase]] = (
                    None
                )
        if event.get("reticle"):
            self.seen["精确瞄准界面"] = None
        if event.get("role") in ("pilot", "titan"):
            self.seen["铁驭" if event["role"] == "pilot" else "泰坦"] = None
        if event.get("aim"):
            self.seen["武器瞄准"] = None
        if event.get("shield_max"):
            self.seen["泰坦护盾"] = None

    def cue(self, name):
        label = _CUES[name][0]
        self.changes[label] = self.changes.get(label, 0) + 1

    def snapshot(self, key):
        return dict(id=key, frames=self.frames, seen=list(self.seen), changes=dict(self.changes))


class Session:
    """One routing generation. Only poll() can touch the filesystem or window APIs."""

    def __init__(self, target, reception=None):
        self.target = target
        self.tag = target.tag
        self.reception = reception
        self.reader = None
        self.pad = elden_online.Feel(*target.pad) if target.pad else None
        self.window = None

        self.last_focus = None
        self.message = ""
        self.unavailable = False
        self.last = ""
        self.last_at = -10.0
        self.clear()

    def clear(self):
        self.state = None
        self.equipped = {}
        self.expires = 0.0
        self.pulses = {}
        self.last = ""

    def foreground(self):
        # Path query only. Do not acquire a DC, enumerate windows or read pixels.
        if self.window is None:
            self.window = hud.WindowReader()
        return self.window.foreground(PureWindowsPath(self.target.root, *hud.PLANS["eldenring"][0]))

    def poll_delay(self):
        if self.target.observer:
            return 0.009 if self.reader is None or self.reader.monitoring else 0.05
        if self.target.combat_log is not None:
            return 0.012 if self.reader is None or self.reader.monitoring else 0.050
        return 0.050 if self.tag in hud.PLANS else 0.016

    def poll(self, now, sides=()):
        if not self.target.enabled:
            return [], "", False
        if self.reader is None:
            if self.tag == "sekiro" and self.target.combat_log is not None:
                reader = sekiro.Reader(self.target.combat_log, self.target.allow_hud)
            elif self.tag == "eldenring" and self.target.observer:
                reader = eldenring.Reader(self.target.allow_hud)
            elif self.tag in hud.PLANS:
                reader = hud.Reader(self.tag)
            elif self.tag == "wukong":
                reader = wukong.Reader()
            else:
                reader = titanfall2.Reader()
            reader.configure(self.target.root)
            self.reader = reader
        events = self.reader.poll(now, sides) if sides else self.reader.poll(now)
        return events, getattr(self.reader, "message", ""), getattr(self.reader, "unavailable", False)

    def _cue(self, name, now, scale=1.0):
        if self.reception is not None:
            self.reception.cue(name)
        self.pulses[name] = now, max(0.35, min(1.2, scale))
        self.last = _CUES[name][0]
        self.last_at = now

    def accept(self, batch, now):
        events, self.message, self.unavailable = batch
        if self.state is None or self.expires <= now:
            self.clear()
        for event in events:
            if event["game"] != self.tag:
                continue
            kind = event["event"]
            if kind == "reset":
                self.clear()
                continue
            if kind in ("state", "charge"):
                # A reset and the new baseline can arrive in the same reader poll.
                old = self.state
                self.state = event
                if self.reception is not None:
                    self.reception.observe(event)
                self.expires = now + (
                    0.18 if self.tag in hud.PLANS and not event.get("fight_log") else 0.32
                )
                if event.get("er_live"):
                    self.expires = now + (115 - event.get("age_ms", 0)) / 1000
                    if not event["alive"]:
                        self.pulses.clear()
                if self.tag == "wukong" and old and old["focus_level"] < event["focus_level"]:
                    self._cue("focus", now, 0.80 + 0.08 * event["focus_level"])
                if self.tag == "titanfall2" and event.get("role_changed"):
                    self._cue(event["role"], now)
                continue
            if not self.state:
                continue
            if kind == "damage":
                self._cue("damage", now, 0.7 + min(0.50, event.get("intensity", 0.3) * 2))
            elif self.tag in hud.PLANS and kind in _CUES and kind.startswith("bar_"):
                self._cue(kind, now, 0.55 + min(0.6, event["pixels"] / 78))
            elif self.tag == "sekiro" and kind == "fewer_markers":
                self._cue(kind, now)
            elif self.tag == "eldenring" and kind in ("ammo_1", "ammo_2") and self.state.get("reticle"):
                self._cue(kind, now)
            elif self.tag == "eldenring" and self.state.get("er_live") and kind in elden_feedback.CUES:
                if kind == "er_arrow":
                    self.pulses.pop("er_shot", None)
                self._cue(kind, now, event.get("scale", 1.0))
            elif self.tag == "sekiro" and kind in sekiro.ACTIONS and self.state.get("fight_log"):
                self._cue(kind, now)
            elif self.tag == "wukong":
                name = event["weapon"]
                if name in _CUES:
                    self._cue(
                        name,
                        now,
                        0.78 + 0.12 * event["focus_level_before"] if name == "charged_heavy" else 1,
                    )
            elif self.tag == "titanfall2":
                role = self.state["role"]
                gun = self.state["weapon"]
                if kind == "fire":
                    name = "heavy_fire" if role == "pilot" and gun in _HEAVY else role + "_fire"
                    self._cue(name, now, 0.76 if gun in _LIGHT else 1)
                elif kind == "reload":
                    self._cue(kind, now, 1.18 if role == "titan" else 1)
                elif kind == "melee":
                    self._cue(role + "_melee", now)
                elif role == "pilot" and kind in ("wall_run", "cloak"):
                    self._cue(kind, now)
                elif role == "titan" and kind in ("shield_empty", "doomed"):
                    self._cue(kind, now)
                elif role == "titan" and kind == "shield_loss":
                    self._cue(kind, now, 0.48 + min(0.62, 2 * event["intensity"]))

    def _armed(self, fx):
        s = self.state
        if self.tag == "eldenring" and s.get("er_live"):
            return elden_feedback.arm(fx, s)
        if self.tag == "eldenring" and s.get("reticle"):
            # A visible sight does not tell a bow from a crossbow or prove draw.
            fx.label = "精确瞄准界面"
            fx.right = zoned([0, 0, 1, 1, 1, 2, 2, 3, 3, 4])
            return True
        if self.tag == "eldenring" and self.equipped:
            names = []
            for side, category in self.equipped.items():
                setattr(fx, side, resistance(category))
                names.append(("左手" if side == "left" else "右手") + CATEGORIES[category])
            fx.label = "装备图标 · " + " / ".join(names)
            return True
        if self.tag == "wukong" and s["event"] == "charge":
            level = s["focus_level"]
            strength = min(6, 1 + level + round(2 * s["draw"]))
            fx.right = zoned([0, 0, 1, 1, 2, 2, strength, strength, strength, strength])
            fx.label = f"棍势 {level} 层 · 蓄力"
            return True
        if self.tag == "titanfall2":
            titan = s["role"] == "titan"
            gun = s["weapon"]
            fx.label = "泰坦" if titan else "铁驭"
            if gun == "unarmed" or s["melee_active"] or s["reloading"]:
                return True
            if s["aim"]:
                fx.left = feedback(2, 3 if titan else 2)
                fx.label += " · 瞄准"
            strength = 5 if titan else 4 if gun in _HEAVY else 2 if gun in _LIGHT else 3
            fx.right = weapon(3, 7 if strength > 3 else 6, strength)
            return True
        return False

    def render(self, now, motors):
        if self.state is None or now >= self.expires:
            return None
        fx = Effect(source=self.tag, color=(40, 193, 172))
        armed = self._armed(fx)
        strongest = 0
        for name, (stamp, scale) in list(self.pulses.items()):
            label, duration, left, lf, right, rf = _CUES[name]
            age = now - stamp
            if not 0 <= age < duration:
                del self.pulses[name]
                continue
            decay = (1.0 - age / duration) ** 2
            if name in (
                "reload",
                "titan",
                "see_through",
                "smash_counter",
                "doomed",
                "fewer_markers",
                "wolf_deathblow",
                "wolf_lightning",
                "er_deflected",
                "er_break",
                "er_reload",
            ):
                # A second discrete detent, with silence in between.
                decay = max(0.0, 1.0 - (age / duration) * 3.0) ** 2
                if age >= duration * 0.50:
                    decay = 0.78 * (2 - age / duration * 2) ** 2
            weight = decay * scale
            if left * weight > fx.amplitude_l:
                fx.amplitude_l, fx.frequency_l = min(0.78, left * weight), lf
            if right * weight > fx.amplitude_r:
                fx.amplitude_r, fx.frequency_r = min(0.78, right * weight), rf
            if weight * max(left, right) > strongest:
                strongest = weight * max(left, right)
                fx.label = label
            if name in elden_feedback.CUES:
                elden_feedback.transient(fx, self.state, name, age)
            elif name.endswith("_fire") and age < 0.064 and fx.right != OFF:
                fx.right = vibration(
                    2, 4 if name == "titan_fire" else 3, 25 if name == "titan_fire" else 35
                )
            elif name == "charged_heavy" and age < 0.065:
                fx.right = OFF
            elif name == "ammo_2" and age < 0.060 and self.state.get("reticle"):
                fx.right = OFF
        if not self.pulses and not armed:
            return None  # Real XInput curves remain available between visible changes.
        if armed and not self.pulses:
            # Preserve low environmental rumble without generating synthetic trigger hits.
            fx.amplitude_l, fx.amplitude_r = (motor.level(now) * 0.62 for motor in motors)
        return fx

    def status(self, now):
        active = self.state is not None and now < self.expires
        message = self.message
        state = "active" if active else "unavailable" if self.unavailable else "waiting"
        if not self.target.enabled:
            state, message = "off", "可单独为本游戏开启"
        elif active and self.tag == "wukong":
            message = f"棍势 {self.state['focus_level']} / {self.state['focus_max_level']}"
            if self.state["event"] == "charge":
                message += " · 蓄力中"
        elif active and self.tag == "titanfall2":
            message = "泰坦" if self.state["role"] == "titan" else "铁驭"
            message += " · " + self.state["weapon"]
            if self.state["reloading"]:
                message += " · 换弹中"
            elif self.state["aim"]:
                message += " · 瞄准"
            if self.state.get("doomed"):
                message += " · 濒毁"
            elif self.state.get("shield_max"):
                message += f" · 护盾 {self.state['shield']} / {self.state['shield_max']}"
            if self.state.get("wall_running"):
                message += " · 滑墙"
            if self.state.get("cloaked"):
                message += " · 隐身"
        elif not message:
            message = "等待前台状态栏" if self.tag in hud.PLANS else "等待离线脚本数据"
        source = SOURCES[self.tag]
        if self.tag == "eldenring" and self.target.observer:
            if active and self.state.get("er_live"):
                source = "离线插件 · 战斗状态"
            elif not active:
                source = "离线插件与状态栏" if self.target.allow_hud else "等待离线插件"
        if self.tag == "sekiro" and self.target.combat_log is not None:
            if active and self.state.get("fight_log"):
                source = "战斗记录 · 玩家动作"
            elif not active:
                source = "等待战斗记录" if not self.target.allow_hud else "战斗记录与状态栏"
        return dict(
            id=self.target.key,
            source=source,
            state=state,
            message=message,
            last=self.last if active and now - self.last_at < 4.0 else "",
        )
