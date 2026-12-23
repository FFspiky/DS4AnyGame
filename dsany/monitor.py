"""Bounded local input/output history sampled by the HID owner, never by the UI."""

import time
from collections import deque
from threading import Lock


class LiveMonitor:
    # One point per ~21 ms. The UI can skip frames without losing short impulses.
    def __init__(self):
        self.lock = Lock()
        self.reset()

    def reset(self):
        with self.lock:
            self.last_at = -1
            self.points = deque(maxlen=144)
            self.pressed = deque(maxlen=24)
            self.last_buttons = None
            self.last_cue = None
            self.last_cue_at = 0

    def observe(self, state, now):
        key = (state["b0"], state["b1"], state["b2"])
        if key != self.last_buttons:
            self.last_buttons = key
            with self.lock:
                self.pressed.append((now, key))

    def sample(self, fx, levels, now):
        with self.lock:
            left_signal, right_signal = levels
            if self.points and now - self.last_at < 0.019:
                p = self.points[-1]
                p[1] = max(p[1], left_signal)
                p[2] = max(p[2], right_signal)
            else:
                self.points.append([round(now * 1000), left_signal, right_signal])
                self.last_at = now
            if max(left_signal, right_signal) > 0 or (
                fx.source not in ("paused", "idle") and (fx.left[0] != 5 or fx.right[0] != 5)
            ):
                self.last_cue_at = now
                self.last_cue = fx.label

    def snapshot(self, state, since=0):
        now = time.monotonic()
        with self.lock:
            inputs = dict(state)
            # Hold short button taps for two display frames. Never sent to a game.
            for t, key in reversed(self.pressed):
                if now - t > 0.072 or not inputs:
                    break
                inputs["b0"] |= key[0] & 0xF0
                inputs["b1"] |= key[1]
                inputs["b2"] |= key[2]
                if inputs["b0"] & 15 == 8 and key[0] & 15 < 8:
                    inputs["b0"] = (inputs["b0"] & 0xF0) | (key[0] & 15)
            return {
                "t": round(now * 1000),
                "input": inputs,
                "points": [p[:] for p in self.points if p[0] >= since],
                "cue": self.last_cue if now - self.last_cue_at < 0.6 else None,
            }
