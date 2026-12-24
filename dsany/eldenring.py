"""Foreground-only Elden Ring observer. Pixel access is a separate consent."""

from pathlib import PureWindowsPath

from . import hud
from .elden_combat import NAMES, STYLES, Tracker
from .elden_stream import Channel
from .window_read import WindowReader

_PAUSED = {
    2: "未确认单人离线，动作读取已暂停",
    3: "等待载入角色与场景",
    4: "离线插件已停止，请退出游戏后检查版本",
    5: "游戏弹窗中，已暂停战斗动作",
}


def _reset():
    return dict(game="eldenring", event="reset")


def describe(state):
    style = state["style"]
    left = NAMES.get(state["left"], "")
    right = NAMES.get(state["right"], "")
    if style in (2, 3):
        return STYLES[style] + (" · " + right if right else "")
    return " · ".join(
        x for x in (STYLES[style], "左 " + left if left else "", "右 " + right if right else "") if x
    )


class Reader:
    def __init__(self, use_hud):
        self.use_hud = use_hud
        self.screen = None
        self.channel = None
        self.tracker = Tracker()
        self.message = ""
        self.unavailable = False
        self.configure(None)

    def configure(self, root):
        self.root = root
        self.expected = PureWindowsPath(root, *hud.PLANS["eldenring"][0]) if root else None
        self.pid = 0
        self._stop()

    def _stop(self):
        self.monitoring = False
        self.active = False
        self.head = 0
        self.tracker.reset()
        self.fallback = None
        self.icons = {}
        self.next_hud = 0.0

    def _fallback(self, now, sides, why):
        reset = []
        if self.monitoring:
            self._stop()
            reset = [_reset()]
        self.message = why
        if not self.use_hud:
            return reset
        if self.fallback is None:
            self.fallback = hud.Reader("eldenring")
            self.fallback.configure(self.root)
        if now >= self.next_hud:
            self.next_hud = now + 0.05
            reset.extend(self.fallback.poll(now, sides))
            self.icons = self.fallback.icons
        self.unavailable = self.fallback.unavailable
        self.message += " · " + self.fallback.message
        return reset

    def poll(self, now, sides=()):
        self.unavailable = False
        if self.screen is None:
            self.screen = WindowReader()
        pid = self.screen.foreground_pid(self.expected) if self.expected else None
        events = []
        if not pid or pid != self.pid:
            self._stop()
            self.pid = pid
            events = [_reset()]
        if not pid:
            self.message = "等待切回艾尔登法环本体"
            return events
        try:
            if self.channel is None:
                self.channel = Channel()
            batch = self.channel.poll(pid, self.head)
        except (OSError, ValueError):
            return events + self._fallback(now, sides, "动作帧中断或过期")
        if batch is None:
            return events + self._fallback(now, sides, "等待离线插件 · 需另行加载")
        if self.screen.foreground_pid(self.expected) != pid:
            self._stop()
            self.message = "等待切回艾尔登法环本体"
            return [_reset()]
        if batch.discontinuity or self.fallback is not None:
            self._stop()
            events = [_reset()]
        self.monitoring = True
        self.head = batch.head
        for frame in batch.samples:
            if isinstance(frame, int):
                self.tracker.reset()
                self.active = False
                self.message = _PAUSED[frame]
                events = [_reset()]
                continue
            chunk = self.tracker.observe(frame)
            if chunk[0]["event"] == "reset":
                events = []
            events.extend(chunk)
            self.active = True
        if self.active and batch.samples:
            states = [e for e in events if e.get("er_live")]
            for state in states:
                state["age_ms"] = batch.age
            self.message = describe(states[-1]) + f" · {batch.age} ms"
        return events
