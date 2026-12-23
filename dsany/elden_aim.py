"""Opt-in Elden Ring precision HUD. Measure visible digits, never infer a shot."""

from functools import lru_cache

# Outer diagonal strokes above and below the reticle, then the two ammo slots.
BOXES = ((718, 385, 882, 430), (718, 470, 882, 515), (36, 798, 120, 852))

# Generic digit centre lines on a 9 x 13 grid. No game artwork or OS font required.
_PATHS = (
    ((4, 1), (2, 1.5), (1, 4), (1, 9), (2, 11), (4, 12), (6, 11), (7, 9), (7, 4), (6, 2), (4, 1)),
    ((2, 3), (4, 1), (4, 12), (2, 12), (7, 12)),
    ((1, 3), (2, 1.5), (4, 1), (6, 1.5), (7, 3), (6, 5), (1, 12), (8, 12)),
    ((1, 2), (3, 1), (6, 1.5), (7, 3), (6, 5), (3, 6), (6, 6.5), (7, 9), (6, 11), (3, 12), (1, 11)),
    ((6, 12), (6, 1), (0, 9), (8, 9)),
    ((7, 1), (2.5, 1), (1.5, 5.5), (5, 5.5), (7, 7), (7, 9), (5, 11), (3, 12), (1, 11)),
    (
        (7, 1),
        (4, 2),
        (2, 4),
        (1, 7),
        (1, 9),
        (2, 11),
        (4, 12),
        (6, 11),
        (7, 9),
        (6, 6),
        (4, 5.5),
        (1, 7),
    ),
    ((1, 3), (2, 1), (8, 1), (3, 12)),
    (
        (4, 6),
        (2, 5),
        (1, 3),
        (2, 1),
        (6, 1),
        (7, 3),
        (5, 6),
        (2, 8),
        (1, 10),
        (3, 12),
        (6, 11.5),
        (7, 9),
        (4, 6),
    ),
    ((1, 12), (4, 11), (6, 9), (7, 5), (6, 2), (4, 1), (2, 2), (1, 4), (2, 6), (4, 7), (7, 5)),
)


# Depending on raster alignment the foot of a 2 may sit one row above
# the bottom of the slot. Treat both shapes as the same candidate so an
# alternative 2 can never lower the required margin against e.g. a 3.
_SHORT_TWO = ((1, 2.5), (2, 1.5), (4, 1), (6, 1.5), (7, 3), (6.5, 5.5), (1, 11), (7.5, 11))


@lru_cache(maxsize=1)
def _digits():
    import numpy as np

    y, x = np.mgrid[0:13, 0:9]
    banks = []
    for points in (*_PATHS, _SHORT_TWO):
        masks = []
        for shift in (-0.75, 0, 0.75):
            dist = np.full(y.shape, 100.0)
            for (a, b), (c, d) in zip(points, points[1:]):
                u, v = c - a, d - b
                dx, dy = x - a - shift, y - b
                t = np.clip((dx * u + dy * v) / (u * u + v * v), 0, 1)
                dist = np.minimum(dist, (dx - t * u) ** 2 + (dy - t * v) ** 2)
            ink = np.exp(-dist * 0.88)
            masks.append(ink / np.linalg.norm(ink))
        banks.append(masks)
    return np.asarray(banks, dtype=np.float32)


def _digit(cell):
    """Distinguish empty (-1) from uncertain (None). Reject ambiguous shapes."""
    import numpy as np

    data = np.clip((cell - 66.0) / 125.0, 0, 1)
    count = int((data > 0.30).sum())
    if count < 3:
        return -1
    if not 10 <= count <= 69 or data[:4].max() < 0.38 or data[-3:].max() < 0.38:
        return None
    score = (_digits() * data).sum(axis=(2, 3)).max(axis=1) / np.linalg.norm(data)
    score[2] = max(score[2], score[10])
    first, second = np.argsort(-score[:10])[:2]
    if score[first] < 0.69 or score[first] - score[second] < 0.065:
        return None
    return int(first)


def _number(level, right):
    unit = _digit(level[33:46, right - 9 : right])
    tens = _digit(level[33:46, right - 19 : right - 10])
    if unit is None or tens is None or tens == 0:
        return None
    if tens == -1:
        return unit
    return None if unit == -1 else 10 * tens + unit


def _reticle(upper, lower):
    import numpy as np

    offset = np.arange(22, 65)
    for row, strip in ((offset - 21, upper[::-1]), (offset - 20, lower)):
        # Each arm must stand out against both adjacent patches. A single slash,
        # a bright patch of sky or a centre dot cannot qualify on its own.
        for sign in (-1, 1):
            col = 82 + sign * offset
            samples = strip[row[:, None], col[:, None] + np.arange(-7, 8)].mean(axis=2)
            centre = samples[:, 5:10].max(axis=1)
            surround = np.maximum(samples[:, :3].mean(axis=1), samples[:, -3:].mean(axis=1))
            if ((centre >= 95) & (centre - surround >= 16)).sum() < 27:
                return False
    return True


def observe(regions):
    """Return two visible slot counts only while both HUD structures are present."""
    import numpy as np

    top, bottom, slots = regions
    if not _reticle(top, bottom):
        return None
    level = slots.mean(axis=2)
    for x in (8, 45):
        area = level[:, x : x + 28]
        border = area[6:12].mean(axis=1).max()
        inner = area[13:31].mean()
        if border < 48 or border - inner < 17 or inner > 104:
            return None
    # Suppress strongly coloured decoration or ammo icons behind the numbers.
    level[np.ptp(slots, axis=2) > 55] = 0
    return _number(level, 37), _number(level, 76)


class Tracker:
    """Require consecutive, stable readings in both slots. Store no pixels."""

    def __init__(self):
        self.history = []
        self.at = None

    def update(self, sample, now):
        if sample is None or self.at is None or not 0 < now - self.at < 0.18:
            self.history.clear()
        self.at = now
        if sample is None:
            return None, []
        self.history.append(sample)
        if len(self.history) < 2:
            return None, []
        same = sample == self.history[-2]
        cue = []
        if len(self.history) == 4:
            a = self.history.pop(0)
            if same and a == self.history[0] and None not in a and None not in sample:
                delta = tuple(x - y for x, y in zip(a, sample, strict=True))
                if delta in ((1, 0), (0, 1)) and sample[delta.index(1)] >= 0:
                    cue.append({"event": "ammo_" + str(delta.index(1) + 1)})
        return sample if same else (None, None), cue
