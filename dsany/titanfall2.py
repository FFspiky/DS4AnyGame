"""Read two bounded Northstar Safe I/O snapshots from an offline TF2 campaign."""

import re
import stat
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Reader"]

_MAPS = frozenset(
    "sp_training sp_crashsite sp_sewers1 sp_boomtown_start sp_boomtown sp_boomtown_end "
    "sp_hub_timeshift sp_timeshift_spoke02 sp_beacon sp_beacon_spoke0 sp_tday sp_s2s "
    "sp_skyway_v1".split()
)
_FOLDER = Path("R2Northstar/save_data/DS4AnyGame.Campaign")
_SLOTS = ("ds4ag_tf2_0.txt", "ds4ag_tf2_1.txt")
_LIMIT = 512
_FRESH = 0.40
_EDGE = 0.25


@dataclass(frozen=True, slots=True)
class _Frame:
    session: tuple[str, int, int]  # map, Unix second at start, initial PlatformTime in ms
    seq: int
    segment: int
    sent: int  # Lower bound on source Unix time in ms
    clock: int  # PlatformTime, ms
    tick: int  # Game clock, used only for discontinuities
    role: str
    hp: int = 0
    maximum: int = 0
    cloak: int = 0
    melee: int = 0
    weapon: str = "-"
    equipment: int = 0
    aim: int = 0
    reload: int = 0
    actions: int = 0
    kind: str = "-"
    action_at: int = 0
    hits: int = 0
    loss: int = 0
    hit_at: int = 0
    wall_running: int | None = None
    has_soul: int = 0
    shield: int = 0
    shield_max: int = 0
    doomed: int = 0


def _uint(field):
    if not (1 <= len(field) <= 10 and field.isdecimal()) or int(field) > 2**31 - 1:
        raise ValueError("invalid counter")
    return int(field)


def _ms(field):
    if not re.fullmatch(r"[0-9]{1,10}\.[0-9]{3}", field):
        raise ValueError("invalid timestamp")
    return int(field.replace(".", ""))


def _decode(raw, slot):
    w = raw.decode("ascii").split(" ")
    # Keep existing v2 deployments usable. Missing fields mean unknown, not off.
    fields = {"DS4AG_TF2/2": 28, "DS4AG_TF2/3": 33}.get(w[0])
    if (
        not fields or len(w) not in (14, fields) or w[1] != "SP"
        or w[2] not in _MAPS
        or w[-2:] != ["END", w[5]]
    ):
        raise ValueError("incomplete or foreign snapshot")

    born, origin = _uint(w[3]), _ms(w[4])
    seq, segment, second = map(_uint, w[5:8])
    phase, clock, tick = map(_ms, w[8:11])
    if (
        not seq or seq % 2 != slot or not segment or not 0 < born <= second
        or phase > 1000 or origin > clock or phase > clock + 1
    ):
        raise ValueError("invalid session")
    header = ((w[2], born, origin), seq, segment, second * 1000 + phase, clock, tick, w[11])
    if len(w) == 14 and w[11] == "reset":
        return _Frame(*header)
    if (
        len(w) != fields or w[11] not in ("pilot", "titan")
        or not re.fullmatch(r"-|[A-Za-z0-9_]{1,40}", w[16])
        or w[21] not in ("-", "fire", "reload", "melee")
    ):
        raise ValueError("invalid campaign state")
    f = _Frame(
        *header, *map(_uint, w[12:16]), w[16], *map(_uint, w[17:21]),
        w[21], _ms(w[22]), _uint(w[23]), _uint(w[24]), _ms(w[25]),
        *map(_uint, w[26:-2]),
    )
    if (
        not 0 < f.hp <= f.maximum
        or any(bit > 1 for bit in (f.cloak, f.melee, f.aim, f.reload))
        or (f.weapon == "-" and (f.aim or f.reload or f.kind in ("fire", "reload")))
        or (f.kind == "-") != (f.actions == 0)
        or (not f.actions and f.action_at) or (f.actions and not origin <= f.action_at <= clock)
        or (not f.hits and (f.hit_at or f.loss))
        or (f.hits and not (origin <= f.hit_at <= clock and 0 < f.loss < f.maximum))
        or any(bit > 1 for bit in (f.wall_running or 0, f.has_soul, f.doomed))
        or (f.role == "titan" and f.wall_running)
        or (f.role == "pilot" and f.has_soul)
        or (not f.has_soul and (f.shield or f.shield_max or f.doomed))
        or f.shield > f.shield_max
    ):
        raise ValueError("invalid sample fields")
    return f


def _events(f, old, age):
    base = {
        "game": "titanfall2",
        "role": f.role,
        "weapon": f.weapon if f.weapon != "-" else "unarmed",
    }
    events = [
        dict(
            base, event="state", aim=f.aim, health=f.hp, max_health=f.maximum,
            cloaked=bool(f.cloak), reloading=bool(f.reload), melee_active=bool(f.melee),
        )
    ]
    if f.role == "pilot" and f.wall_running is not None:
        events[0]["wall_running"] = bool(f.wall_running)
    if f.has_soul:
        events[0].update(shield=f.shield, shield_max=f.shield_max, doomed=bool(f.doomed))
    if old is None:
        return events

    def fresh(stamp):
        return old.clock < stamp <= f.clock and age + (f.clock - stamp) / 1000 <= _EDGE

    # The script counts verified edges on game frames, including edges between writes.
    # A skipped sequence may coalesce events, but never synthesizes a burst.
    same_gun = f.equipment == old.equipment and f.weapon == old.weapon
    if fresh(f.action_at) and (
        (same_gun and f.actions > old.actions) or (not same_gun and f.kind == "melee")
    ):
        events.append(dict(base, event=f.kind))
    if f.hits > old.hits and fresh(f.hit_at):
        events.append(dict(base, event="damage", intensity=f.loss / f.maximum))
    # These are sampled state changes without a separate action timestamp.
    # Drop discontinuities instead of guessing what occurred between snapshots.
    if (
        f.seq == old.seq + 1 and f.tick > old.tick and f.clock > old.clock
        and age + (f.clock - old.clock) / 1000 <= _EDGE
    ):
        if f.role == "pilot":
            if f.wall_running and old.wall_running == 0:
                events.append(dict(base, event="wall_run"))
            if f.cloak and not old.cloak:
                events.append(dict(base, event="cloak"))
        elif f.has_soul and old.has_soul:
            if f.shield_max == old.shield_max and f.shield < old.shield:
                events.append(dict(
                    base, event="shield_loss" if f.shield else "shield_empty",
                    intensity=(old.shield - f.shield) / f.shield_max,
                ))
            if f.doomed and not old.doomed:
                events.append(dict(base, event="doomed"))
    return events


def _regular(info):
    return not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


class Reader:
    """Only the two files owned by DS4AnyGame.Campaign; no log scan or file creation."""

    def __init__(self):
        self._folder = None
        self._cache = {}
        self._last = None
        self._retired = deque(maxlen=12)
        self._expires = self._next_read = 0.0
        self._pending_reset = False

    def configure(self, game_root_or_None):
        root = Path(game_root_or_None) if game_root_or_None else None
        folder = root / _FOLDER if root and not str(root).startswith("\\\\") else None
        if self._folder == folder:
            return
        self._release()
        self._folder = folder
        self._cache.clear()
        self._retired.clear()
        self._last = None
        self._next_read = 0.0

    def _release(self):
        self._pending_reset |= bool(self._expires)
        self._expires = 0.0

    def _read(self, slot, wall):
        path = self._folder / _SLOTS[slot]
        info = path.lstat()
        age = wall - info.st_mtime
        if (
            not stat.S_ISREG(info.st_mode) or not _regular(info) or info.st_nlink > 1
            or not 0 < info.st_size <= _LIMIT or not -0.02 <= age < _FRESH
        ):
            return None
        key = (info.st_mtime_ns, info.st_size, info.st_ino)
        cached = self._cache.get(slot)
        if cached and cached[0] == key:
            frame = cached[1]
        else:
            with path.open("rb") as stream:
                data = stream.read(_LIMIT + 1)
            after = path.lstat()
            if len(data) != info.st_size or key != (after.st_mtime_ns, after.st_size, after.st_ino):
                return None
            frame = _decode(data, slot)
            self._cache[slot] = key, frame

        # The filesystem timestamp only bounds time since the async save completed.
        # Also bound time since acquisition, even for an old write that just completed.
        source_age = wall - frame.sent / 1000
        if not -0.02 <= source_age < _FRESH or frame.session in self._retired:
            return None
        old = self._last
        if old and (frame.session[1] < old.session[1] or frame.sent // 1000 < old.sent // 1000):
            return None
        return frame, max(0.0, age, source_age)

    def _latest(self, wall):
        # Reject links in every component controlled by the mod environment.
        for directory in (self._folder.parent.parent, self._folder.parent, self._folder):
            info = directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or not _regular(info):
                raise OSError("invalid campaign directory")
        samples = []
        missing = 0
        for slot in range(len(_SLOTS)):
            try:
                item = self._read(slot, wall)
            except FileNotFoundError:
                self._cache.pop(slot, None)
                missing += 1
                continue
            except (OSError, ValueError):
                # Safe I/O truncates before writing. The other slot can still be complete.
                continue
            if item is not None:
                samples.append(item)
        if not samples:
            if missing == len(_SLOTS):
                self._release()
            return None

        def order(item):
            f = item[0]
            return f.session[1], f.sent // 1000, f.seq

        samples.sort(key=order, reverse=True)
        top = samples[0][0]
        if len(samples) == 2 and samples[1][0].session != top.session:
            # No total ordering of independent VM clocks within a single Unix second.
            if order(samples[0])[:2] == order(samples[1])[:2]:
                self._release()
                return None
        return samples[0]

    def _accept(self, f, now, age):
        last = self._last
        if last and f.session != last.session:
            self._retired.append(last.session)
            self._release()
            last = None
        if last and f.seq <= last.seq:
            return []
        if last and (
            f.segment < last.segment or f.clock < last.clock or f.tick < last.tick
            or f.sent + 2 < last.sent
        ):
            self._release()
            return []
        self._last = f
        if f.role == "reset":
            self._release()
            return []

        old = last if self._expires else None
        # Only the reader can distinguish an adjacent role transition from a
        # new map, a missed loss of control or a stale snapshot after loading.
        changed_role = (
            old is not None and f.role != old.role and f.seq == old.seq + 1
            and f.segment == old.segment + 1 and 0 < f.clock - old.clock
            and age + (f.clock - old.clock) / 1000 <= _EDGE
        )
        if old and (
            f.segment != old.segment or f.role != old.role or f.maximum != old.maximum
            or f.clock - old.clock > 400 or f.equipment < old.equipment or f.hits < old.hits
            or (f.equipment == old.equipment and f.actions < old.actions)
        ):
            self._release()
            old = None
        if old and (f.weapon != old.weapon or f.equipment != old.equipment):
            self._release()
        events = _events(f, old, age)
        if changed_role:
            events[0]["role_changed"] = True
        self._expires = now + _FRESH - age
        return events

    def poll(self, now):
        if self._expires and now >= self._expires:
            self._release()
        events = []
        if self._folder and now >= self._next_read:
            self._next_read = now + 0.008
            try:
                item = self._latest(time.time())
                if item:
                    events = self._accept(item[0], now, item[1])
            except OSError:
                self._release()
                self._next_read = now + 0.10
        if self._pending_reset:
            events.insert(0, {"game": "titanfall2", "event": "reset"})
            self._pending_reset = False
        return events
