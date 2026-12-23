"""Optional offline Black Myth: Wukong telemetry. No game or device operations."""

import json
import math
import os
import stat
import time
from collections import deque
from pathlib import Path

__all__ = ["Reader"]

_FRAME = Path("b1/Binaries/Win64/ue4ss/Mods/DS4AnyGame_Wukong/Scripts/DS4AnyGame_Wukong.json")
_MAX_BYTES = 1536
_TTL = 0.35
_EDGE_TTL = 0.16
_GAP_MS = 250
_SPELLS = {10095, 10505, 10507, 10509, 10516, 10518, 10519, 10520, 10521}
_CHARGE = {*range(10835, 10840), *range(10870, 10880)}
_HEADER = {"schema", "game", "session", "sent", "seq", "tick", "segment", "active"}
_MARKERS = ("heavy", "light", "spell", "impact", "damage", "parry")
_BRANCHES = ("see_through", "smash_counter", "retreat_counter")
_INACTIVE = {
    1: "等待本地悟空角色",
    2: "未确认单人模式，已停用",
    3: "暂停、菜单或过场",
    4: "角色属性暂不可用",
    5: "游戏接口不可用，请核对脚本和游戏版本",
    6: "脚本已卸载",
}
_BODY = {
    "level",
    "cap",
    "focus_milli",
    "limit_milli",
    "charge_id",
    "spell_id",
    "pre_level",
    "released",
    *_MARKERS,
}


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _decode(data):
    f = json.loads(data.decode("ascii"), object_pairs_hook=_object)
    if not isinstance(f, dict) or type(f.get("active")) is not bool:
        raise ValueError("not a frame")
    if f.get("schema") not in (1, 2) or f.get("game") != "wukong":
        raise ValueError("wrong source")
    fields = _HEADER | (_BODY if f["active"] else set())
    if f["schema"] == 2:
        fields.update(("dodge", "branch") if f["active"] else ("reason",))
    if f.keys() != fields:
        raise ValueError("wrong fields")
    session = f["session"]
    if not isinstance(session, str) or not 1 <= len(session) <= 48 or not session.isascii():
        raise ValueError("invalid session")
    for key in f.keys() - {"game", "session", "active", "released"}:
        if type(f[key]) is not int or not 0 <= f[key] < 2**53:
            raise ValueError("invalid scalar")
    if not f["seq"] or not f["sent"]:
        raise ValueError("invalid clock")
    if not f["active"]:
        if f["schema"] == 2 and f["reason"] not in _INACTIVE:
            raise ValueError("invalid status")
        return f
    if f.get("dodge", 0) > f["tick"] or (
        f.get("branch", 0) and (not f["parry"] or f["branch"] >= len(_BRANCHES))
    ):
        raise ValueError("invalid defence marker")
    if not f["segment"] or not 1 <= f["cap"] <= 8 or max(f["level"], f["pre_level"]) > f["cap"]:
        raise ValueError("invalid focus level")
    if not 1 <= f["limit_milli"] <= 10**9 or f["focus_milli"] > f["limit_milli"]:
        raise ValueError("invalid focus")
    if f["charge_id"] and f["charge_id"] not in _CHARGE:
        raise ValueError("unknown charge")
    if f["spell_id"] and f["spell_id"] not in _SPELLS:
        raise ValueError("unknown spell")
    if any(f[key] > f["tick"] for key in _MARKERS) or bool(f["spell_id"]) != bool(f["spell"]):
        raise ValueError("invalid action")
    if type(f["released"]) is not bool or ((f["released"] or f["pre_level"]) and not f["heavy"]):
        raise ValueError("invalid recovery")
    return f


def _read(path, last_file):
    # Only the fixed files in this local installation are eligible.
    for directory in reversed(path.parents[: len(_FRAME.parts)]):
        entry = directory.lstat()
        if (
            not stat.S_ISDIR(entry.st_mode)
            or getattr(entry, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise FileNotFoundError
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or not 0 < info.st_size <= _MAX_BYTES
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or info.st_nlink > 1
    ):
        return None
    key = (info.st_mtime_ns, info.st_size, info.st_ino)
    if key == last_file:
        return None
    with path.open("rb") as stream:
        data = stream.read(_MAX_BYTES + 1)
        actual = os.fstat(stream.fileno())
    if not data.endswith(b"\n") or len(data) > _MAX_BYTES or len(data) != actual.st_size:
        return None
    if (actual.st_mtime_ns, actual.st_size, actual.st_ino) != key:
        return None
    age = time.time() - actual.st_mtime
    if not -0.05 <= age < _TTL:
        return None
    f = _decode(data)
    # Lua's os.time() has whole-second resolution. Check it as well as mtime
    # so copying an old file does not turn it into current game state.
    if not -0.05 <= actual.st_mtime - f["sent"] < 1.1:
        return None
    return f, key, max(0.0, age)


def _events(f, previous, age):
    state = {
        "game": "wukong",
        "event": "state",
        "weapon": "",
        "focus_level": f["level"],
        "focus_max_level": f["cap"],
        "focus": f["focus_milli"] / 1000,
        "focus_max": f["limit_milli"] / 1000,
    }
    if f["charge_id"]:
        state.update(
            event="charge",
            weapon="staff",
            skill_id=f["charge_id"],
            draw=f["focus_milli"] / f["limit_milli"],
        )
    result = [state]
    if previous is None:
        return result

    def recent(name):
        marker = f[name]
        return previous["tick"] < marker and age + (f["tick"] - marker) / 1000 <= _EDGE_TTL

    def pulse(kind, label, power, duration, **fields):
        result.append(
            {
                "game": "wukong",
                "event": kind,
                "weapon": label,
                "intensity": power,
                "duration_ms": duration,
                "side": "both",
                **fields,
            }
        )

    # Use the last sampled action in this layer. A skill ID means casting,
    # never proof that the spell succeeded or hit an enemy.
    action = max(("heavy", "spell", "light"), key=f.__getitem__)
    if recent(action):
        if action == "spell":
            pulse("fire", "spell", 0.60, 140, skill_id=f["spell_id"])
        elif action == "heavy":
            label = "charged_heavy" if f["released"] else "heavy_recovery"
            pulse("melee", label, 0.82, 160, focus_level_before=f["pre_level"])
        else:
            pulse("melee", "light_recovery", 0.34, 85)
    # A locked enemy can also take damage from allies or ongoing effects.
    if recent("impact"):
        pulse("impact", "locked_target_hp", 0.35, 75)
    if recent("damage"):
        pulse("damage", "player_hp", 0.65, 170)
    if "dodge" in f and recent("dodge"):
        pulse("impact", "precise_dodge", 0.34, 89)
    if recent("parry"):
        pulse("impact", _BRANCHES[f.get("branch", 0)], 0.91, 125)
    return result


class Reader:
    """Use one instance per routing loop. Poll with time.monotonic() seconds."""

    def __init__(self):
        self._path = self._previous = self._last_file = None
        self._deadline = self._next_read = 0.0
        self._pending = False
        self._retired = deque(maxlen=32)
        self._session = None
        self._seq = self._tick = self._segment = 0
        self.message = ""

    def configure(self, game_root_or_None):
        path = (
            Path(game_root_or_None) / _FRAME
            if game_root_or_None and not str(game_root_or_None).startswith(("\\\\", "//"))
            else None
        )
        if path != self._path:
            self.message = ""
            self._pending |= self._previous is not None
            self._path = path
            self._previous = self._last_file = None
            self._next_read = 0.0

    def _advance(self, f):
        if self._session != f["session"]:
            if f["session"] in self._retired:
                return False
            if self._session is not None:
                self._retired.append(self._session)
            self._session = f["session"]
        elif (
            f["seq"] <= self._seq
            or f["segment"] < self._segment
            or f["tick"] < self._tick
            or (f["active"] and f["tick"] == self._tick)
        ):
            return False
        self._seq, self._tick, self._segment = f["seq"], f["tick"], f["segment"]
        return True

    def poll(self, now):
        if not math.isfinite(now):
            raise ValueError("expected monotonic seconds")
        events = []

        def reset():
            if self._pending or self._previous is not None:
                events.append({"game": "wukong", "event": "reset"})
                self._previous = None
                self._pending = False

        if self._pending or now >= self._deadline:
            reset()
        if self._path is None or now < self._next_read:
            return events
        self._next_read = now + 0.01
        try:
            sample = _read(self._path, self._last_file)
        except FileNotFoundError:
            reset()
            self.message = "等待离线脚本生成状态文件"
            return events
        except (ValueError, OSError, RecursionError):
            # Partial or locked files never refresh the active state's lifetime.
            return events
        if sample is None:
            return events
        f, self._last_file, age = sample
        if not self._advance(f):
            return events
        if not f["active"]:
            reset()
            self.message = "脚本上次报告 · " + _INACTIVE.get(f.get("reason"), "暂无角色状态")
            return events
        self.message = ""
        p = self._previous
        if p and (
            p["session"] != f["session"]
            or p["schema"] != f["schema"]
            or p["segment"] != f["segment"]
            or f["tick"] - p["tick"] > _GAP_MS
        ):
            reset()
        events.extend(_events(f, self._previous, age))
        self._previous = f
        self._deadline = now + _TTL - age
        return events
