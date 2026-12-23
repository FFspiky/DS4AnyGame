"""Consume a local Sekiro fights CSV. No game process data or external writer is opened here.

The optional source is the community fights export documented in docs/sekiro.zh-CN.md.
Interpret the player's animation record only. Never derive a verdict from attack
windows, buttons, posture thresholds, a second character or a buffered old frame.
"""

import math
import os
import re
import stat
import struct
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import PureWindowsPath

from . import hud
from .window_read import WindowReader

FILENAME = "sekiro-fights.csv"
HEADER = b"t_perf,t_unix,who,chr,entity,npc_param,think_param,locked,hp,hpmax,post,postmax,x,y,z,raw"
_MAX_BATCH = 65536
_MAX_DELAY = 0.18
_CONTINUITY = 0.09
_QUIET = 0.25

# Narrow lists of observed player responses. An input, a weapon rebound against
# the enemy's guard, an ambiguous hit or a guard-break knockback is not enough.
_DEFLECT = {
    50130000,
    50130100,
    50130101,
    50130102,
    50130200,
    50130201,
    50130202,
    50130301,
    50130302,
    50130700,
    50139900,
    50139910,
    50139930,
    50190501,
}
_GUARD = {
    50120000,
    50120101,
    50120102,
    50120104,
    50120105,
    50120201,
    50120202,
    50120205,
    50120301,
    50120302,
    50129910,
    50129930,
}
_BREAK = {
    190000,
    190001,
    190010,
    190011,
    190050,
    190060,
    190061,
    50190100,
    50190150,
    76405400,
    76421400,
}
# Count the paired deathblow action itself, not the dash into it or its follow-up.
_DEATHBLOW = {
    221510000,
    221510100,
    227510000,
    227510100,
    228510000,
    228510100,
    242510000,
    242510100,
    243510000,
    221511700,
    228511700,
    243511700,
}
_MIKIRI = {221511800, 227511800, 228511800, 242511800, 243511800}
_SKILLS = {
    "wolf_break": _BREAK,
    "wolf_deathblow": _DEATHBLOW,
    "wolf_mikiri": _MIKIRI,
    "wolf_guard": _GUARD,
    "wolf_deflect": _DEFLECT,
}
_CATCH = {102900, 102930}
_SEND = {50308900, 50308910}
_TRACK = _CATCH | _SEND | set().union(*_SKILLS.values())
ACTIONS = frozenset(_SKILLS) | {"wolf_lightning"}


@dataclass(frozen=True, slots=True)
class Frame:
    clock: float
    epoch: float
    actor: int
    hp: int
    maximum: int
    posture_max: int
    starts: Counter


def decode(line):
    """Decode one completed CSV row. Ignore other actors and discard the raw record."""
    if len(line) > 1024:
        raise ValueError("long row")
    fields = line.removesuffix(b"\r").split(b",")
    if len(fields) != 16:
        raise ValueError("wrong columns")
    if fields[2] == b"boss":
        return None
    if (
        fields[2] != b"wolf"
        or any(fields[4:8])
        or not re.fullmatch(rb"0x[0-9a-f]{1,16}", fields[3])
        or not int(fields[3], 16)
        or not all(re.fullmatch(rb"\d{1,12}\.\d{4}", v) for v in fields[:2])
        or not all(re.fullmatch(rb"\d{1,7}", v) for v in fields[8:12])
        or not re.fullmatch(rb"[0-9a-f]{576}", fields[15])
    ):
        raise ValueError("unusable player record")
    hp, maximum, posture, posture_max = map(int, fields[8:12])
    if not (0 < hp <= maximum and 0 <= posture <= posture_max and posture_max):
        raise ValueError("inactive player")

    # The export contains ten recent animation updates in a circular list.
    # Only a new first step may cause a pulse. Additive layers can obscure the
    # newest step, or leave exactly the same starting step in several rows.
    data = bytes.fromhex(fields[15].decode("ascii"))
    head = struct.unpack_from("<I", data, 232)[0]
    if head >= 10:
        raise ValueError("invalid history index")
    starts = Counter()
    for slot in range(10):
        animation, before, after = struct.unpack_from("<iff", data, 32 + 20 * slot)
        if animation in _TRACK:
            if not math.isfinite(before) or not math.isfinite(after):
                raise ValueError("invalid step")
            if before == 0 and 0 < after <= 0.1:
                starts[(animation, after)] += 1
    return Frame(float(fields[0]), float(fields[1]), hash(fields[3]), hp, maximum, posture_max, starts)


class Tracker:
    def __init__(self):
        self.reset()

    def reset(self):
        self.last = None
        self.caught = None
        self.cooldown = {}
        self.pending_loss = None
        self.last_action = -1.0

    def observe(self, frame):
        old = self.last
        delta = frame.clock - old.clock if old else 0.0
        if (
            not old
            or old.actor != frame.actor
            or old.maximum != frame.maximum
            or old.posture_max != frame.posture_max
            or not 0 < delta <= _CONTINUITY
            or not 0 < frame.epoch - old.epoch <= _CONTINUITY
            or abs(frame.epoch - old.epoch - delta) > 0.04
        ):
            self.reset()
            self.last = frame
            return None
        self.last = frame
        observed = {a for (a, step), n in frame.starts.items() if n > old.starts[a, step]}
        if observed & _CATCH:
            self.caught = frame.clock
        sent = observed & _SEND and self.caught is not None and 0 < frame.clock - self.caught <= 2
        if observed & _SEND:
            self.caught = None
        kinds = [kind for kind, actions in _SKILLS.items() if not actions.isdisjoint(observed)]
        if sent:
            kinds.append("wolf_lightning")
        if "wolf_break" in kinds:
            kinds = ["wolf_break"]
        # A chip hit or break may debit HP one frame before the player's
        # response appears. Keep the specific cue clean in either ordering.
        if kinds or observed & _CATCH:
            self.pending_loss = None
            self.last_action = frame.clock
        if len(kinds) > 1:
            return None
        if not kinds:
            if (
                frame.hp < old.hp
                and frame.clock - self.last_action > 0.05
                and self.pending_loss is None
            ):
                self.pending_loss = frame.clock
            if self.pending_loss is not None and frame.clock - self.pending_loss >= 0.038:
                self.pending_loss = None
                return "damage"
            return None
        kind = kinds[0]
        gap = 0.9 if kind == "wolf_deathblow" else 0.35 if kind == "wolf_break" else 0.055
        if frame.clock - self.cooldown.get(kind, -1.0) < gap:
            return None
        self.cooldown[kind] = frame.clock
        if kind in ("wolf_break", "wolf_deathblow"):
            self.caught = None
        return kind


def _link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


class Log:
    """Tail only newly appended complete lines. No raw rows or file handles survive a poll."""

    def __init__(self, path):
        self.path = path
        self.tracker = Tracker()
        self.epoch = 0.0
        self.reset()

    def reset(self):
        self.identity = None
        self.position = 0
        self.expires = 0.0
        self.tracker.reset()
        self.message = "等待离线战斗 CSV"

    def _read(self):
        if (
            str(self.path).startswith("\\\\")
            or _link(self.path.parent.lstat())
            or _link(info := self.path.lstat())
            or not stat.S_ISREG(info.st_mode)
        ):
            raise ValueError("expected local file")
        with self.path.open("rb", buffering=0) as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or _link(info):
                raise ValueError("not a file")
            key = (info.st_dev, info.st_ino)
            size = info.st_size
            prefix = stream.read(len(HEADER) + 2)
            if not prefix.startswith((HEADER + b"\r\n", HEADER + b"\n")):
                raise ValueError("unknown header")
            if key != self.identity or not 0 <= size - self.position <= _MAX_BATCH:
                self.reset()
                self.identity = key
                self.position = size
                self.message = "等待新增战斗帧"
                return []
            if size == self.position:
                return []
            stream.seek(self.position)
            data = stream.read(size - self.position)
        end = data.rfind(b"\n") + 1
        if len(data) - end > 1024:
            raise ValueError("oversized row")
        self.position += end
        return data[:end].split(b"\n")[:-1]

    def poll(self, now):
        try:
            rows = self._read()
        except FileNotFoundError:
            self.reset()
            return []
        except (OSError, ValueError):
            self.reset()
            self.message = "CSV 暂时不可读，请核对格式"
            return []
        wall = time.time()
        if self.expires and now >= self.expires:
            self.tracker.reset()
            self.expires = 0.0
            self.message = "战斗记录已暂停"
        result = []
        for line in rows:
            try:
                frame = decode(line)
            except ValueError:
                self.tracker.reset()
                self.expires = 0.0
                result.clear()
                self.message = "等待有效的玩家记录"
                continue
            if not frame:
                continue
            if not -0.015 <= wall - frame.epoch <= _MAX_DELAY:
                self.tracker.reset()
                self.expires = 0.0
                result.clear()
                self.message = "记录延迟过高，需要实时写入"
                continue
            if frame.epoch <= self.epoch:
                continue
            self.epoch = frame.epoch
            kind = self.tracker.observe(frame)
            self.expires = now + min(_QUIET, 0.36 - max(0.0, wall - frame.epoch))
            lag = max(0, round((wall - frame.epoch) * 1000))
            self.message = f"玩家动作 · 最新帧延迟 {lag} ms"
            if not result:
                result.append(dict(game="sekiro", event="state", fight_log=True, frames=0))
            result[0]["frames"] += 1
            if kind and (kind != "damage" or len(result) == 1):
                # A delayed batch must never play a queue of past clashes.
                result[1:] = [dict(game="sekiro", event=kind)]
        return result


class Reader:
    """Foreground-only CSV with a separately consented, lower-priority HUD fallback."""

    def __init__(self, path, use_hud):
        self.log = Log(path)
        self.use_hud = use_hud
        self.screen = None
        self.fallback = None
        self.message = ""
        self.unavailable = False
        self.active = False
        self.next_hud = 0.0

    @property
    def monitoring(self):
        return self.log.identity is not None

    def configure(self, root):
        self.expected = PureWindowsPath(root, "sekiro.exe") if root else None
        self.log.epoch = 0.0
        self.log.reset()
        self.active = False
        self.fallback = None

    def poll(self, now):
        if not self.screen:
            self.screen = WindowReader()
        if not self.expected or not self.screen.foreground(self.expected):
            self.log.reset()
            self.fallback = None
            self.active = False
            self.message = "等待切回游戏窗口"
            return [dict(game="sekiro", event="reset")]

        events = self.log.poll(now)
        active = now < self.log.expires
        reset = [dict(game="sekiro", event="reset")] if self.active != active else []
        self.active = active
        if active:
            self.fallback = None
            self.message = self.log.message
            return reset + events
        if not self.use_hud:
            self.message = self.log.message
            return reset
        if not self.fallback:
            self.fallback = hud.Reader("sekiro")
            self.fallback.configure(self.expected.parent)
            self.next_hud = now
        if now >= self.next_hud:
            self.next_hud = now + 0.05
            reset.extend(self.fallback.poll(now))
        self.message = self.log.message + " · " + self.fallback.message
        return reset
