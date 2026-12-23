"""CET snapshot consumer. Fresh game data only, with event baselines per stream."""

import json
import math
import time
from pathlib import Path

from .driving import DrivingEffects
from .protocol import OFF, bow, feedback, vibration, weapon
from .telemetry import Effect

MOD_RELATIVE = Path("bin/x64/plugins/cyber_engine_tweaks/mods/DS4AnyGame")
MAX_BYTES = 16384
FRESH_SECONDS = 0.6
EVENT_GAP = 0.3


def _numbers(obj, fields, limit):
    for key in fields:
        n = obj.get(key, 0)
        if type(n) not in (int, float) or not -limit <= n <= limit:
            raise ValueError("Invalid " + key)


def validate(data):
    if len(data) > MAX_BYTES:
        raise ValueError("Cyberpunk snapshot too large")
    s = json.loads(data)
    if not isinstance(s, dict) or type(s.get("schema")) is not int or s["schema"] != 1:
        raise ValueError("Invalid Cyberpunk snapshot")
    if (
        type(s.get("active")) is not bool
        or not isinstance(s.get("session"), str)
        or not 0 < len(s["session"]) <= 100
    ):
        raise ValueError("Invalid session")
    for key in ("seq", "segment", "sample_ms", "revision"):
        n = s.get(key, None if key == "seq" else 0)
        if type(n) is not int or not 0 <= n < 2**53:
            raise ValueError("Invalid " + key)
    _numbers(
        s,
        (
            "shots",
            "ammo",
            "capacity",
            "charge",
            "weapon_state",
            "melee_state",
            "health",
            "upper_body",
            "vehicle_state",
        ),
        1e9,
    )
    for key in ("weapon", "weapon_id", "player_id", "status", "error", "degraded"):
        if key in s and (not isinstance(s[key], str) or len(s[key]) > 1000):
            raise ValueError("Invalid " + key)
    for key in ("aiming", "reloading"):
        if key in s and type(s[key]) is not bool:
            raise ValueError("Invalid " + key)
    v = s.get("vehicle")
    if v is not None:
        if not isinstance(v, dict) or ("id" in v and type(v["id"]) not in (str, int)):
            raise ValueError("Invalid vehicle")
        for key in ("driver", "skidding", "in_air", "engine_on", "collision"):
            if key in v and type(v[key]) is not bool:
                raise ValueError("Invalid vehicle " + key)
        _numbers(
            v,
            (
                "speed",
                "rpm",
                "max_rpm",
                "gear",
                "slip",
                "suspension",
                "handbrake",
                "vx",
                "vy",
                "vz",
                "right_z",
            ),
            1e8,
        )
    return s


FIREARMS = [
    ("shotgun", "霰弹枪", 4, 0.65),
    ("sniper", "狙击枪", 4, 0.6),
    ("revolver", "左轮", 3, 0.5),
    ("rifle", "步枪", 3, 0.4),
    ("machinegun", "机枪", 3, 0.38),
    ("handgun", "手枪", 2, 0.32),
    ("launcher", "发射器", 4, 0.52),
]


def _reloading(s):
    return s.get("reloading") or s.get("weapon_state") == 2 or s.get("upper_body") == 3


def _driver(s):
    return bool(s.get("vehicle") and s["vehicle"].get("driver"))


class CyberpunkSource:
    def __init__(self, runtime):
        self.runtime = Path(runtime)
        self.path = self.last_path = None
        self.last_at = self.last_read_at = 0
        self.last_key = self.last_read = self.data = None
        self.reset_pulses()
        self.info = {"installed": False, "packets": 0, "error": None, "game_path": None}
        self.configure()

    def configure(self, root=None):
        if root is None:
            try:
                root = Path(
                    json.loads((self.runtime / "games.json").read_text("utf-8-sig"))["cyberpunk2077"]
                )
            except (OSError, ValueError, KeyError, TypeError):
                root = self.runtime / "not-installed"
        root = Path(root)
        self.path = root / MOD_RELATIVE / "telemetry.json"
        self.info.update(installed=(root / MOD_RELATIVE / "init.lua").is_file(), game_path=str(root))

    def fresh(self, now):
        return (
            self.data is not None
            and self.last_path == self.path
            and 0 <= now - self.last_at < FRESH_SECONDS
            and self.data.get("status") != "shutdown"
        )

    def reset_pulses(self):
        self.shot_until = self.reload_until = self.melee_until = self.damage_until = 0
        self.shot_at = self.burst_span = 0
        self.damage = 0
        self.melee_kind = None
        self.primed = False
        self.driving = DrivingEffects()

    def _weapon_edges(self, s, previous, now):
        state = s.get("weapon_state")
        if _reloading(s) or state in (3, 6, 7):
            self.shot_until = 0
        elif "shots" in previous and s.get("shots", 0) > previous["shots"]:
            # Keep the original single shot and trigger. Overlapping body pulses
            # need a quiet tail or a full-auto burst becomes a constant tone.
            self.burst_span = 0.8 * max(0.02, now - self.shot_at) if now < self.shot_until else 0
            self.shot_at = now
            self.shot_until = now + 0.11
        if state in (3, 6, 7):
            self.reload_until = 0
        elif ("ammo" in previous and s.get("ammo", 0) > previous["ammo"]) or (
            _reloading(s)
            and not _reloading(previous)
            and any(k in previous for k in ("reloading", "weapon_state", "upper_body"))
        ):
            self.reload_until = now + 0.16
        melee = s.get("melee_state")
        if state == 3 and "weapon_state" in previous and previous["weapon_state"] != 3:
            self.melee_kind = "quick"
            self.melee_until = now + 0.12
        elif (
            "melee_state" in previous
            and melee != previous["melee_state"]
            and (melee == 5 or melee is not None and 10 <= melee <= 21)
        ):
            self.melee_kind = melee
            self.melee_until = now + 0.12

    def accept(self, s, now):
        key = (s["session"], s["seq"])
        previous = self.data
        same_session = (
            self.last_path == self.path and self.last_key is not None and key[0] == self.last_key[0]
        )
        if same_session and (key[1] <= self.last_key[1] or now < self.last_at):
            return
        # Missed file polls are normal. A lost time interval, menu or seat change breaks the baseline.
        dt = now - self.last_at
        if previous and "sample_ms" in s and "sample_ms" in previous:
            dt = (s["sample_ms"] - previous["sample_ms"]) / 1000
        contiguous = (
            self.primed
            and same_session
            and self.fresh(now)
            and s["active"]
            and now - self.last_at < EVENT_GAP
            and 0 < dt < EVENT_GAP
            and s.get("segment") == previous.get("segment")
            and s.get("player_id") == previous.get("player_id")
            and _driver(s) == _driver(previous)
        )
        self.info["error"] = str(s["error"])[:240] if s.get("error") else None
        self.info["packets"] += 1
        if not contiguous:
            self.reset_pulses()
        elif "health" in s and "health" in previous:
            loss = previous["health"] - s["health"]
            if loss >= 0.75:
                self.damage_until = now + 0.16
                self.damage = min(0.42, 0.10 + 0.015 * loss)

        if s["active"] and _driver(s):
            self.driving.accept(s["vehicle"], now, dt)
        elif (
            contiguous
            and s.get("weapon_id") == previous.get("weapon_id")
            and s.get("weapon") == previous.get("weapon")
        ):
            self._weapon_edges(s, previous, now)
        else:
            self.shot_until = self.reload_until = self.melee_until = 0
        self.data = s
        self.last_at, self.last_key, self.last_path = now, key, self.path
        self.primed = s["active"] and s.get("status") != "shutdown"

    def read(self):
        """Do all disk I/O and JSON validation outside the HID lock."""
        try:
            path = self.path
            stat = path.stat()
            now = time.monotonic()
            # The writer and the poller can wake on the same Windows timer tick.
            # Retry one concurrent rewrite immediately, never spin on a bad file.
            for _ in range(2):
                stamp = (path, stat.st_mtime_ns, stat.st_size)
                if stat.st_size > MAX_BYTES or abs(time.time() - stat.st_mtime) >= FRESH_SECONDS:
                    return None
                if stamp == self.last_read and now - self.last_read_at < 0.1:
                    return None  # Recheck even an equal stamp on coarse filesystems.
                with path.open("rb", buffering=0) as f:
                    data = f.read(MAX_BYTES + 1)
                stat = path.stat()
                if (
                    not data
                    or len(data) != stat.st_size
                    or stamp != (path, stat.st_mtime_ns, stat.st_size)
                ):
                    continue
                sample = validate(data)
                if path != self.path:
                    return None
                self.last_read, self.last_read_at = stamp, now
                if self.last_path == path and (sample["session"], sample["seq"]) == self.last_key:
                    return None
                return sample
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            return None  # A partially written snapshot is retried on the next pass.

    def poll(self):
        data = self.read()
        if data is not None:
            self.accept(data, time.monotonic())

    def status(self):
        now = time.monotonic()
        live = self.fresh(now)
        s = self.data if live else {}
        return {
            **self.info,
            "active": live,
            "in_game": bool(s.get("active")),
            "age": round(now - self.last_at, 2) if self.data is not None else None,
            "weapon": s.get("weapon", ""),
            "vehicle": s.get("vehicle"),
            **{
                k: s.get(k)
                for k in (
                    "ammo",
                    "capacity",
                    "aiming",
                    "charge",
                    "reloading",
                    "health",
                    "shots",
                    "melee_state",
                    "upper_body",
                    "weapon_state",
                    "vehicle_state",
                    "revision",
                    "degraded",
                    "status",
                )
            },
        }

    def render(self, now, inputs, road_gain=1.0):
        if not self.fresh(now):
            return None
        s = self.data
        fx = Effect(source="cyberpunk", label="赛博朋克 2077 · 暂停", color=(210, 195, 45))
        if not s["active"]:
            return fx
        if now - self.last_at >= EVENT_GAP:
            fx.label = "赛博朋克 2077 · 等待数据"
            return fx
        if _driver(s):
            fx = self.driving.render(s["vehicle"], inputs, now, road_gain)
        else:
            self.weapon_effect(fx, s, now)
        if now < self.damage_until:
            pulse = self.damage * math.exp(-(now - self.damage_until + 0.16) / 0.068)
            fx.amplitude_l = max(fx.amplitude_l, pulse)
            fx.amplitude_r = max(fx.amplitude_r, pulse * 0.75)
            fx.frequency_l = 51
            fx.label += " · 受击"
        return fx

    def _melee_effect(self, fx, now):
        if now >= self.melee_until:
            return
        kind = self.melee_kind
        parry = kind in (5, 10)
        fx.amplitude_r = (0.38 if kind in (12, 13) else 0.23) * math.exp(
            -(now - self.melee_until + 0.12) / 0.066
        )
        fx.amplitude_l = fx.amplitude_r * (1.2 if parry else 0.4)
        fx.label += " · " + ("枪托近战" if kind == "quick" else "招架" if parry else "挥击")

    def weapon_effect(self, fx, s, now):
        item = s.get("weapon", "").lower()
        match = next((x for x in FIREARMS if x[0] in item), None)
        if not match:
            fx.label = "赛博朋克 2077 · " + ("近战武器" if item else "徒手 / 收枪")
            state = s.get("melee_state")
            if state in (6, 7):
                fx.right = bow(1, 7, 4 if state == 7 else 2, 2)
                fx.label += " · 蓄力"
            elif state == 8:
                fx.left = feedback(2, 3)
                fx.label += " · 格挡"
            self._melee_effect(fx, now)
            return
        _, name, force, pulse = match
        fx.label = "赛博朋克 2077 · " + name
        if "ammo" in s:
            fx.right = weapon(3, 6, force) if s["ammo"] > 0 else feedback(7, 1)
        fx.left = feedback(1, 2) if s.get("aiming") else OFF
        state = s.get("weapon_state")
        if _reloading(s):
            fx.right = OFF
            fx.label += " · 换弹"
            if now < self.reload_until:
                fx.amplitude_r = 0.14
            return
        if state in (6, 7):
            fx.right = OFF
            fx.label += " · " + ("保险" if state == 6 else "过热")
            return
        if state == 3:
            fx.right = OFF
            if self.melee_kind == "quick":
                self._melee_effect(fx, now)
            return
        charge = max(0, min(1, s.get("charge", 0)))
        if charge > 0.01:
            fx.right = bow(1, 7, 1 + round(charge * 4), 2)
            fx.label += f" · 蓄能 {charge:.0%}"
        if now < self.reload_until:
            fx.amplitude_r = 0.14
            fx.label += " · 装填完成"
        if now < self.shot_until:
            fx.right = vibration(2, force, 25)
            if self.burst_span:
                pulse *= max(0, 1 - (now - self.shot_at) / self.burst_span)
            fx.amplitude_r, fx.amplitude_l = pulse, pulse * 0.3
            fx.label += " · 开火"
