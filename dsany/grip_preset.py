"""Fixed DSX Type 10 motor patterns for the DualSense haptic HID endpoint."""

import math
import random

_RATE = 3000
_NAMES = ("正弦", "方波", "三角", "锯齿", "白噪", "粉噪")


class GripPreset:
    def __init__(self, kind, frequency, amount, length, start):
        self.kind = kind
        self.frequency = frequency
        self.amplitude = 0.65 * amount / 255
        self.name = _NAMES[kind]
        self.start = start
        self.end = start + length / 1000
        self.frames = length * 3
        self.index = 0
        self.pink = 0.0
        self._noise = random.Random() if kind >= 4 else None

    def chunk(self, now, amount):
        """32 mechanical samples per grip. No speaker, device selection or routing."""
        data = []
        # The caller may resume after a different high-priority source. Skip over
        # missed time rather than playing stale movements or extending the end.
        if now >= self.end:
            return [0] * 64
        late = int((now - self.start) * _RATE) - self.index
        if late > 32:
            self.index += late
        for i in range(32):
            if self.index >= self.frames or now + i / _RATE >= self.end:
                data.extend((0, 0))
                continue
            phase = (self.index * self.frequency % _RATE) / _RATE
            if self.kind == 0:
                v = math.sin(math.tau * phase)
            elif self.kind == 1:
                v = 1 if phase < 0.5 else -1
            elif self.kind == 2:
                v = 1 - 4 * abs(phase - 0.5)
            elif self.kind == 3:
                v = 2 * phase - 1
            else:
                v = self._noise.uniform(-1, 1)
                if self.kind == 5:
                    # Approximate a darker texture within the actuator bandwidth.
                    self.pink = 0.8 * self.pink + 0.37 * v
                    v = max(-1, min(self.pink, 1))
            edge = min(1.0, (self.index + 1) / 5, (self.frames - self.index) / 8)
            sample = round(max(-0.8, min(0.8, v * amount * edge)) * 127)
            data.extend((sample, sample))
            self.index += 1
        return data


def from_parameters(values, now):
    if any(type(x) is not int for x in values):
        raise ValueError("expected integers")
    if values[1:] == [0]:
        return None
    if len(values) != 6 or values[1] != 1:
        raise ValueError("expected a haptic preset or stop")
    _, _, kind, frequency, amount, length = values
    if kind not in range(6) or not 0 <= amount <= 255:
        raise ValueError("invalid haptic type or strength")
    if not 20 <= frequency <= 500 or not 1 <= length <= 5000:
        raise ValueError("invalid haptic frequency or duration")
    return GripPreset(kind, frequency, amount, length, now) if amount else None
