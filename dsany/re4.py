"""Read local REFramework snapshots for the optional RE4 remake adapter."""

import json
import math
import os
import stat
import time
from collections import deque
from pathlib import Path

FRAME_RELATIVE = Path("reframework/data/DS4AnyGame_RE4.json")
MAX_BYTES = 2048
FRESH_SECONDS = 0.40
EDGE_SECONDS = 0.18
GAP_MS = 250

# Explicit equipment IDs only. A knife, grenade or unknown model must not
# inherit a firearm's trigger. Keep the event names understood by SemanticEffects.
_WEAPONS = {
    "pistol": (4000, 4001, 4002, 4003, 4004, 4005, 4501, 6000, 6103, 6112, 6113, 6300),
    "shotgun": (4100, 4101, 4102, 6001, 6100),
    "smg": (4200, 4201, 4202, 6101, 6104),
    "rifle": (4400, 4401, 4402, 6105, 6114),
    "revolver": (4500, 4502),
    "gun": (4600, 4900, 4901, 4902, 6102, 6106, 6111, 6304),
}
_CLASS = {n: kind for kind, ids in _WEAPONS.items() for n in ids}
_POWER = {"pistol": 0.38, "shotgun": 0.86, "smg": 0.29, "rifle": 0.62, "revolver": 0.78, "gun": 0.5}
_HEADER = {"schema", "game", "session", "seq", "segment", "tick", "sent", "active"}
_DATA = {"weapon_id", "aim", "block", "loss", "fire", "reload", "hit"}


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate field")
    return obj


def _uint(value, limit=2**53 - 1):
    return type(value) is int and 0 <= value <= limit


def _decode(raw):
    f = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(f, dict) or not _HEADER <= f.keys():
        raise ValueError("incomplete header")
    if f["game"] != "re4" or not _uint(f["schema"]) or f["schema"] != 1:
        raise ValueError("wrong source")
    session = f["session"]
    if not isinstance(session, str) or not 1 <= len(session) <= 48 or not session.isascii():
        raise ValueError("invalid session")
    if not all(_uint(f[k]) for k in ("seq", "segment", "tick", "sent")) or not f["seq"]:
        raise ValueError("invalid sequence")
    if f["active"] is False and f.keys() == _HEADER:
        return f
    keys = f.keys() - {"ammo"}
    if f["active"] is not True or not f["segment"] or keys != _HEADER | _DATA:
        raise ValueError("incomplete sample")
    if not _uint(f["weapon_id"], 99999) or not _uint(f.get("ammo", 0), 9999):
        raise ValueError("invalid equipment")
    if type(f["aim"]) is not bool or not _uint(f["block"], 2):
        raise ValueError("invalid action")
    if not all(_uint(f[k], f["tick"]) for k in ("fire", "reload", "hit")):
        raise ValueError("invalid edge")
    if (
        type(f["loss"]) not in (float, int)
        or not 0 <= f["loss"] <= 1
        or bool(f["loss"]) != bool(f["hit"])
    ):
        raise ValueError("invalid HP delta")
    return f


def _events(f, previous, age):
    weapon = _CLASS.get(f["weapon_id"], "unarmed")
    gun = weapon != "unarmed"
    base = {"game": "re4", "weapon": weapon}
    if f["block"]:
        events = [{**base, "event": "block", "intensity": 1.0 if f["block"] == 2 else 0.65}]
    else:
        events = [{**base, "event": "state", "aim": int(gun and f["aim"])}]
    if previous is None:
        return events

    def recent(key):
        return previous["tick"] < f[key] and age + (f["tick"] - f[key]) / 1000 <= EDGE_SECONDS

    # Fire and reload share the action layer. If a poll skipped both, only
    # the newest action is still relevant. Damage uses an independent layer.
    if gun and previous["weapon_id"] == f["weapon_id"]:
        if f["reload"] > f["fire"] and recent("reload"):
            events.append({**base, "event": "reload", "intensity": 0.46, "duration_ms": 155})
        elif recent("fire"):
            power = 0.78 if f["weapon_id"] == 4501 else _POWER[weapon]
            events.append({**base, "event": "fire", "intensity": power, "duration_ms": 85})
    if recent("hit"):
        events.append(
            {
                **base,
                "event": "damage",
                "intensity": min(1.0, 0.32 + f["loss"] * 2),
                "duration_ms": 185,
                "side": "both",
            }
        )
    return events


class RE4Reader:
    """Poll with monotonic seconds. The reader never creates or removes files."""

    def __init__(self):
        self._path = None
        self._previous = None
        self._pending_reset = False
        self._expires = self._next_read = 0.0
        self._last_file = None
        self._session = None
        self._retired = deque(maxlen=32)
        self._seq = self._tick = self._segment = 0

    def configure(self, game_root_or_None):
        path = Path(game_root_or_None) / FRAME_RELATIVE if game_root_or_None else None
        if self._path != path:
            self._path = path
            self._pending_reset |= self._previous is not None
            self._previous = self._last_file = None
            self._next_read = 0.0

    def _read(self):
        info = self._path.stat()
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_BYTES:
            return None
        key = (info.st_mtime_ns, info.st_size, info.st_ino)
        if key == self._last_file:
            return None
        with self._path.open("rb") as source:
            data = source.read(MAX_BYTES + 1)
            actual = os.fstat(source.fileno())
        if len(data) != actual.st_size or not 0 < len(data) <= MAX_BYTES:
            return None
        f = _decode(data)
        # The producer's wall clock has second precision. Use the actual
        # file timestamp for subsecond age and the envelope to reject old copies.
        age = time.time() - actual.st_mtime
        if not -0.05 <= age < FRESH_SECONDS or not -0.05 <= actual.st_mtime - f["sent"] < 1.1:
            return None
        self._last_file = (actual.st_mtime_ns, actual.st_size, actual.st_ino)
        return f, max(0.0, age)

    def _accept(self, f):
        if f["session"] != self._session:
            if f["session"] in self._retired:
                return False
            if self._session is not None:
                self._retired.append(self._session)
            self._session = f["session"]
        elif f["seq"] <= self._seq or f["tick"] <= self._tick or f["segment"] < self._segment:
            return False
        self._seq, self._tick, self._segment = f["seq"], f["tick"], f["segment"]
        return True

    def poll(self, now):
        """Return zero or more docs/game-events.md dictionaries in delivery order."""
        if not math.isfinite(now):
            raise ValueError("expected monotonic seconds")
        events = []

        def reset():
            if self._previous is not None or self._pending_reset:
                events.append({"game": "re4", "event": "reset"})
                self._previous = None
                self._pending_reset = False

        if self._pending_reset or now >= self._expires:
            reset()
        if self._path is None or now < self._next_read:
            return events
        self._next_read = now + 0.008
        try:
            sample = self._read()
        except FileNotFoundError:
            reset()
            return events
        except (OSError, ValueError, RecursionError):
            # A partial write never renews the last valid sample's deadline.
            return events
        if sample is None:
            return events
        f, age = sample
        if not self._accept(f):
            return events
        if not f["active"]:
            reset()
            return events
        p = self._previous
        if p and (
            p["session"] != f["session"]
            or p["segment"] != f["segment"]
            or f["tick"] - p["tick"] > GAP_MS
        ):
            reset()
        events.extend(_events(f, self._previous, age))
        self._previous = f
        self._expires = now + FRESH_SECONDS - age
        return events
