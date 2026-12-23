"""Opt-in measurements of player bars, never combat verdicts or button guesses."""

from pathlib import PureWindowsPath

from .equipment import BOXES, fingerprint
from .window_read import WindowReader

PLANS = {
    "sekiro": (("sekiro.exe",), ((65, 802, 535, 837), (600, 765, 1000, 794))),
    "eldenring": (("Game", "eldenring.exe"), ((114, 29, 915, 85),)),
}
# Difference in reference pixels, direction, and minimum gap between short pulses.
_CHANGES = {
    "hp": (10, -1, 0.24),
    "posture": (10, 1, 0.18),
    "fp": (7, -1, 0.22),
    "stamina": (12, -1, 0.32),
}


def _colours(rgb, kind):
    import numpy as np

    r, g, b = rgb.astype(np.int16).transpose(2, 0, 1)
    if kind == "hp":
        return (r >= 62) & (r * 10 > g * 16) & (r * 10 > b * 15)
    if kind == "fp":
        return (b >= 58) & (b * 10 > r * 15) & (b * 10 > g * 11) & (g > r)
    if kind == "stamina":
        return (g >= 52) & (g * 10 > r * 12) & (g * 10 > b * 12)
    return (r >= 63) & (g >= 30) & (r >= g) & (g * 10 > b * 15) & (r * 10 > b * 18)


def _end(mask, start_min, start_max, minimum=10):
    """Require an anchored filled run with small gaps tolerated for JPEG/scaling noise."""
    import numpy as np

    hits = np.flatnonzero(mask)
    if hits.size < minimum or not start_min <= hits[0] <= start_max:
        return None
    breaks = np.flatnonzero(np.diff(hits) > 3)
    last = int(breaks[0]) if breaks.size else hits.size - 1
    if last + 1 < max(minimum, (hits[last] - hits[0]) * 0.86):
        return None
    if hits[last] >= len(mask) - 2:
        return None
    return int(hits[last])


def _bar(img, kind, mid, anchor, tolerance):
    import numpy as np

    mask = _colours(img[mid - 10 : mid + 11], kind)
    line = mask[8:13].sum(axis=0) >= 3
    end = _end(line, *tolerance)
    if end is None:
        return None
    start = int(np.flatnonzero(line)[0])
    # Reject a solid patch of scenery or menu rather than a thin horizontal HUD bar.
    if mask[[0, 1, -2, -1], start : end + 1].mean() > 0.32:
        return None
    return end + 1 - anchor


def _posture(img):
    """A neutral centre marker and two approximately symmetric warm-coloured halves."""
    import numpy as np

    centre = img[12:19, 198:203].astype(np.int16)
    neutral = (centre.min(axis=2) >= 125) & (np.ptp(centre, axis=2) <= 35)
    if neutral.sum(axis=0).max() < 4:
        return None
    mask = _colours(img, "posture")
    line = mask[13:18].sum(axis=0) >= 3
    left = _end(line[197::-1], 0, 4, 4)
    right = _end(line[203:], 0, 4, 4)
    if left is None or right is None or abs(left - right) > 6:
        return None
    extent = 3 + (left + right) // 2
    if mask[[4, 5, 24, 25], 200 - extent : 201 + extent].mean() > 0.32:
        return None
    return extent


def measure(game, regions):
    """Return lengths in 1600x900 reference pixels, never an unobserved maximum."""
    if game == "sekiro":
        health, posture = regions
        hp = _bar(health, "hp", 16, 25, (18, 58))
        if hp is None:
            return None
        values = {"hp": hp}
        extent = _posture(posture)
        if extent is not None:
            values["posture"] = extent
        return values
    if game == "eldenring":
        (image,) = regions
        values = {
            kind: _bar(image, kind, y, 16, (11, 22))
            for kind, y in (("hp", 13), ("fp", 29), ("stamina", 45))
        }
        if all(v is not None for v in values.values()):
            return values
    return None


class BarTracker:
    """Require two valid baseline frames and two agreeing observations per change."""

    def __init__(self):
        self.frames = {}
        self.last = {}
        self.at = None

    def observe(self, values, now):
        if not values or self.at is None or not 0 < now - self.at < 0.24:
            self.frames.clear()
            self.last.clear()
        self.at = now
        result = []
        for key, (minimum, sign, gap) in _CHANGES.items():
            if not values or key not in values:
                self.frames.pop(key, None)
                continue
            current = values[key]
            frames = self.frames.setdefault(key, [])
            frames.append(current)
            if len(frames) < 4:
                continue
            a, b, c, d = frames
            frames.pop(0)
            # Compare the closest edges of a two-frame baseline and the new pair.
            delta = min(sign * c, sign * d) - max(sign * a, sign * b)
            if delta < minimum or now - self.last.get(key, -1.0) < gap:
                continue
            if abs(a - b) > max(5, delta * 0.45):
                continue
            self.last[key] = now
            result.append({"event": "bar_" + key, "pixels": delta})
        return result


class Reader:
    """All sampled pixels die with the read. Only short integer histories survive."""

    def __init__(self, game):
        self.game = game
        self.screen = None
        self.icons = {}
        self.expected = None
        self.tracker = BarTracker()
        self.message = ""
        self.was_visible = False
        self.unavailable = False

    def configure(self, root):
        self.expected = PureWindowsPath(root, *PLANS[self.game][0]) if root else None
        self.tracker = BarTracker()
        self.was_visible = False
        self.icons = {}

    def poll(self, now, sides=()):
        self.icons = {}
        values = None
        self.unavailable = False
        try:
            if self.expected:
                if not self.screen:
                    self.screen = WindowReader()
                bars = PLANS[self.game][1]
                if self.game != "eldenring":
                    sides = ()
                boxes = bars + tuple(BOXES[side] for side in sides)
                regions = self.screen.read(self.expected, boxes)
                if regions is not None:
                    values = measure(self.game, regions[: len(bars)])
                    if values:
                        self.icons = {
                            side: fingerprint(strip)
                            for side, strip in zip(sides, regions[len(bars) :], strict=True)
                        }
                self.message = "等待前台游戏窗口" if regions is None else "等待可辨认的状态栏"
        except ValueError:
            self.unavailable = True
            self.message = "需要 16∶9 窗口，分辨率 720p 至 4K"
        except (AttributeError, OSError, ImportError):
            self.unavailable = True
            self.message = "窗口读取不可用，可尝试无边框窗口"
        events = self.tracker.observe(values, now)
        if values:
            self.was_visible = True
            self.message = "已识别" + "、".join(
                {"hp": "生命", "fp": "专注", "stamina": "精力", "posture": "自身架势"}[k]
                for k in values
            )
            return [{"game": self.game, "event": "state"}] + [
                dict(event, game=self.game) for event in events
            ]
        if self.was_visible:
            self.was_visible = False
            return [{"game": self.game, "event": "reset"}]
        return []
