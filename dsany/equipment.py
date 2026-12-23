"""Per-user Elden Ring armament labels. Store contrast comparisons, never frames."""

import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from .protocol import bow, feedback, weapon, zoned

BOXES = {"left": (48, 724, 104, 788), "right": (206, 724, 262, 788)}
CATEGORIES = {
    "blade": "轻刃",
    "heavy": "重武器",
    "shield": "盾牌",
    "bow": "弓",
    "crossbow": "弩",
    "staff": "法杖",
}
_SIDES = {"left": "左手", "right": "右手"}
_MAX = 12
_HEX = re.compile(r"[0-9a-f]{100}")


def fingerprint(rgb):
    """400 ternary contrast tests between neighbouring cells on a 14 x 16 grid."""
    import numpy as np

    if rgb.shape != (64, 56, 3):
        return None
    r, g, b = rgb.astype(np.float32).transpose(2, 0, 1)
    luma = (0.25 * r + 0.625 * g + 0.125 * b).reshape(16, 4, 14, 4).mean(axis=(1, 3))
    if not np.isfinite(luma).all() or np.percentile(luma, 98) - np.percentile(luma, 12) < 28:
        return None
    diff = np.concatenate(
        (
            (luma[:, 2:] - luma[:, :-2]).ravel(),
            (luma[2:] - luma[:-2]).ravel(),
            (luma[3:15, 7] - luma[3:15, 5]).ravel(),
        )
    )
    high = int.from_bytes(np.packbits(diff >= 9).tobytes(), "big")
    low = int.from_bytes(np.packbits(diff <= -9).tobytes(), "big")
    if min(high.bit_count(), low.bit_count()) < 12 or (high | low).bit_count() < 49:
        return None
    return high, low


def similarity(a, b):
    if not a or not b:
        return 0
    matches = (a[0] & b[0]).bit_count() + (a[1] & b[1]).bit_count()
    opposite = (a[0] & b[1]).bit_count() + (a[1] & b[0]).bit_count()
    size = (a[0] | a[1]).bit_count() + (b[0] | b[1]).bit_count()
    return max(0, 2 * (matches - opposite) / max(1, size))


def resistance(category):
    # Equipment selection only. Never turn a trigger release into a combat event.
    if category == "bow":
        return bow(1, 7, 3, 2)
    if category == "crossbow":
        return weapon(3, 6, 3)
    if category == "heavy":
        return zoned([0, 0, 1, 1, 2, 2, 3, 4, 4, 5])
    if category == "shield":
        return feedback(2, 3)
    if category == "staff":
        return zoned([0, 1, 1, 1, 2, 2, 2, 2, 2, 2])
    return feedback(3, 1)


@dataclass(frozen=True)
class Mark:
    side: str
    category: str
    code: tuple

    def public_file(self):
        return [self.side, self.category, *(f"{v:0100x}" for v in self.code)]

    @classmethod
    def parse(cls, entry):
        if not isinstance(entry, list) or len(entry) != 4:
            raise ValueError()
        side, category, high, low = entry
        if (
            side not in BOXES
            or category not in CATEGORIES
            or not _HEX.fullmatch(high)
            or not _HEX.fullmatch(low)
        ):
            raise ValueError()
        a, b = int(high, 16), int(low, 16)
        if a & b or min(a.bit_count(), b.bit_count()) < 12 or (a | b).bit_count() < 49:
            raise ValueError()
        return cls(side, category, (a, b))


class Equipment:
    """Operations are serialized by Engine.lock. Disk writes use their own queue lock."""

    def __init__(self, runtime):
        self._path = Path(runtime) / "equipment.json"
        self._save_lock = threading.Lock()
        self.identity = None
        self.marks = ()
        self.revision = 0
        self.saved = 0
        self.generation = 0
        self.learning = None
        self.matches = {}
        self.previous = {}
        self.hold = {}
        self.last_at = -1.0
        self.message = ""
        try:
            if self._path.stat().st_size > 8192:
                raise ValueError()
            data = json.loads(self._path.read_text("utf-8"))
            if (
                not isinstance(data, dict)
                or data.get("format") != 1
                or not re.fullmatch("[0-9a-f]{64}", data["install"])
                or not isinstance(data["marks"], list)
                or len(data["marks"]) > _MAX
            ):
                raise ValueError()
            self.marks = tuple(Mark.parse(entry) for entry in data["marks"])
            self.identity = data["install"]
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            pass

    def save(self, lock):
        # Never block output on filesystem I/O. Concurrent erase always wins over an older request.
        with self._save_lock:
            with lock:
                if self.saved == self.revision:
                    return
                revision, marks, identity = self.revision, self.marks, self.identity
            try:
                if not marks:
                    self._path.unlink(missing_ok=True)
                else:
                    data = dict(format=1, install=identity, marks=[m.public_file() for m in marks])
                    tmp = self._path.with_suffix(".tmp")
                    tmp.write_text(json.dumps(data), "utf-8")
                    tmp.replace(self._path)
            except OSError:
                with lock:
                    self.message = "装备记录未能写入，请检查运行目录权限"
                raise
            with lock:
                self.saved = revision

    def reset(self):
        self.generation += 1
        self.learning = None
        self.previous.clear()
        self.matches.clear()
        self.hold.clear()
        self.last_at = -1
        self.message = ""

    def control(self, action, side, category, token, now):
        if action == "clear":
            self.reset()
            self.marks = ()
            self.identity = None
            self.revision += 1
            self.message = "已清空本机装备记录"
        elif action == "cancel":
            self.reset()
            self.message = "已取消本次学习"
        elif action == "learn":
            if not token:
                raise ValueError("请先开启状态栏识别，连接手柄并进入离线游戏")
            if side not in BOXES or category not in CATEGORIES:
                raise ValueError("请选择手别和装备类别")
            if self.learning:
                raise ValueError("已有学习任务，请先取消")
            if self.marks and self.identity != token:
                raise ValueError("游戏安装位置已改变，请先清空之前的装备记录")
            self.reset()
            self.learning = (side, category, now + 20.0)
            self.message = "请切回游戏并保持选定的装备图标可见"
        else:
            raise ValueError("未知装备操作")

    def _expire(self, now):
        if self.learning and now >= self.learning[2]:
            self.reset()
            self.message = "未找到稳定的可见图标，未保存"
        if now - self.last_at >= 0.18:
            self.matches.clear()
            self.previous.clear()
            self.hold.clear()

    def sides(self, token, now):
        self._expire(now)
        if not token:
            return ()
        sides = {m.side for m in self.marks} if self.identity == token else set()
        if self.learning:
            sides.add(self.learning[0])
        return tuple(sorted(sides))

    def _classify(self, side, sample):
        best = {}
        for m in self.marks:
            if m.side == side:
                best[m.category] = max(best.get(m.category, 0), similarity(sample, m.code))
        ranking = sorted(best.items(), key=lambda item: -item[1])
        if not ranking or ranking[0][1] < 0.80:
            return None
        if len(ranking) > 1 and ranking[0][1] - ranking[1][1] < 0.095:
            return None
        return ranking[0][0]

    def observe(self, icons, token, now):
        sides = self.sides(token, now)
        self.last_at = now
        self.matches = {}
        for side in sides:
            code = icons.get(side)
            cat = self._classify(side, code) if code and self.identity == token else None
            if cat and cat == self.previous.get(side):
                self.matches[side] = cat
            self.previous[side] = cat

        if not self.learning or not token:
            return
        side, category, _ = self.learning
        code = icons.get(side)
        if not code:
            self.hold.clear()
            return
        start, candidate, frames = self.hold.get(side, (now, code, 0))
        if similarity(candidate, code) < 0.83:
            start, candidate, frames = now, code, 0
        self.hold[side] = (start, candidate, frames + 1)
        if now - start < 0.80 or frames < 8:
            return
        self.reset()
        keep = tuple(m for m in self.marks if m.side != side or similarity(candidate, m.code) < 0.85)
        if len(keep) >= _MAX:
            self.message = "已记住 12 个图标，请清空后再试"
            return
        self.identity = token
        self.marks = keep + (Mark(side, category, candidate),)
        self.revision += 1
        self.message = "已记住" + _SIDES[side] + "图标 · " + CATEGORIES[category]

    def status(self, token, now):
        self._expire(now)
        live = token and token == self.identity
        return dict(
            count=len(self.marks),
            learning=bool(self.learning),
            remaining=max(0, int(self.learning[2] - now + 0.999)) if self.learning else 0,
            message=self.message,
            can_learn=bool(token and not self.learning),
            **{side: CATEGORIES.get(self.matches.get(side), "") if live else "" for side in BOXES},
        )
