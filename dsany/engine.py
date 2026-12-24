"""Feedback arbitration, persistent preferences and hardware-independent previews."""

import json
import logging
import math
import threading
import time
from collections import deque
from pathlib import Path

from . import VERSION, elden_online, signal_preview
from .assettocorsa import AssettoReader
from .cs2 import GameState
from .cyberpunk import CyberpunkSource
from .device import DeviceWorker
from .equipment import Equipment
from .events import DsxState, SemanticEffects, normalize_event
from .f1 import F1Parser
from .game_signals import Reception, Session
from .generic import STYLES, GenericEffects
from .preview import DURATION, LABELS, SHIFT_AT, SHIFT_PERIOD, SHIFT_TESTS, preview
from .protocol import scale_trigger
from .re4 import RE4Reader
from .receivers import Receivers
from .telemetry import (
    DEFAULT_SHIFT_GRIP,
    DEFAULT_SHIFT_MODE,
    FH6_ID,
    KICK_THROTTLE,
    SHIFT_MODES,
    Effect,
    ForzaEffects,
)

PROFILES = (*STYLES, "racing", "mods")
LEVELS = {
    "strength": 0.65,
    "trigger_strength": 1.0,
    "road_strength": 1.0,
    "fh6_shift_strength": 1.0,
    "fh6_shift_grip": DEFAULT_SHIFT_GRIP,
}


class Engine:
    def __init__(self, runtime):
        self.runtime = Path(runtime)
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.settings_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.logs = deque(maxlen=80)
        self.mode = "steam"
        self.game_profile = None
        self.game_style = "auto"
        self.active_game_id = None
        self.active_adapter = None
        self.re4_root = None
        self.cs2_key = None
        self.restrict_sources = False
        self.equipment = Equipment(self.runtime)
        self.reception = {}
        self.assetto = AssettoReader()
        self.assetto_samples = 0
        self.enabled = True
        self.keep_alive = True
        self.audio_enabled = False
        self.audio_frames = deque(maxlen=10)
        self.audio_status = "已关闭"
        self.threads = []
        self.receivers = Receivers(self)
        self.sources = self.receivers.sources
        self.rumble_updates = 0
        self.phase_l = self.phase_r = 0
        self.output = Effect()
        self.cyberpunk = CyberpunkSource(runtime)
        self.device = DeviceWorker(self)
        self.load()
        self._reset_signals()

    def load(self):
        try:
            obj = json.loads((self.runtime / "settings.json").read_text("utf-8-sig"))
            if not isinstance(obj, dict):
                raise ValueError()
        except (OSError, ValueError):
            obj = {}
        for key, default in LEVELS.items():
            v = obj.get(key, default)
            ceiling = 1.5 if key == "fh6_shift_grip" else 1.0
            setattr(self, key, v if type(v) in (float, int) and 0 <= v <= ceiling else default)
        self.profile = obj.get("profile") if obj.get("profile") in PROFILES else "auto"
        shift = obj.get("fh6_shift_mode")
        self.fh6_shift_mode = shift if shift in SHIFT_MODES else DEFAULT_SHIFT_MODE
        self.keep_alive = obj.get("keep_alive", True) is not False
        self.enabled = obj.get("enabled", True) is not False
        for name in ("forza", "f1"):
            port = obj.get(name + "_port")
            if type(port) is int and 1024 <= port <= 65535 and port not in (6969, 26761):
                self.sources[name]["port"] = port
        if self.sources["forza"]["port"] == self.sources["f1"]["port"]:
            self.sources["f1"]["port"] = 20777 if self.sources["forza"]["port"] != 20777 else 20778

    def preferences(self):
        return {
            **{key: getattr(self, key) for key in LEVELS},
            "profile": self.profile,
            "fh6_shift_mode": self.fh6_shift_mode,
            "keep_alive": self.keep_alive,
            "enabled": self.enabled,
            "forza_port": self.sources["forza"]["port"],
            "f1_port": self.sources["f1"]["port"],
        }

    def _save(self, values):
        temp = self.runtime / "settings.tmp"
        temp.write_text(json.dumps(values, ensure_ascii=False, indent=2), "utf-8")
        temp.replace(self.runtime / "settings.json")

    def save(self):
        self._save(self.preferences())

    def configure(self, values):
        with self.settings_lock:
            if self.mode in ("native", "usb") and (values.get("audio_enabled") or "profile" in values):
                raise ValueError("原生模式由游戏直接控制反馈，请先切换输入模式")
            old = self.preferences()
            new = {**old, **{k: v for k, v in values.items() if k in old}}
            rebind = {
                name: new[name + "_port"]
                for name in ("forza", "f1")
                if old[name + "_port"] != new[name + "_port"]
                or (name + "_port" in values and not self.sources[name]["bound"])
            }
            if rebind:
                self.receivers.rebind(rebind, lambda: self._save(new) if old != new else None)
            elif old != new:
                self._save(new)
            with self.lock:
                if "f1" in rebind:
                    self.f1.reset()
                if self.vehicle_source in rebind:
                    self.forza.reset()
                    self.telemetry = None
                    self.forza_at = 0
                if self.enabled != new["enabled"] or self.profile != new["profile"]:
                    self._reset_signals()
                for key, value in values.items():
                    if key not in ("forza_port", "f1_port"):
                        setattr(self, key, value)
                if not self.enabled:
                    self.audio_enabled = False
                if not self.audio_enabled:
                    self.audio_frames.clear()
                if not self.enabled:
                    self.output = self.paused()
                if not old["enabled"] and self.enabled:
                    self.log("已恢复自定义反馈")

    def log(self, message):
        with self.lock:
            self.logs.appendleft({"time": time.strftime("%H:%M:%S"), "text": message})
        logging.getLogger("dsany").info(message)

    def thread(self, name, fn, *args):
        thread = threading.Thread(target=fn, args=args, name=name, daemon=True)
        self.threads = [t for t in self.threads if t.is_alive()]
        self.threads.append(thread)
        thread.start()

    def start(self):
        self.receivers.start()
        self.device.start()
        self.thread("Game-telemetry", self.game_loop)
        self.thread("AC-telemetry", self.assetto_loop)
        self.thread("Audio-capture", self.audio_loop)
        self.log("反馈服务已启动")

    def set_context(self, game, cs2_key=None, re4_root=None):
        with self.lock:
            self.active_game_id = (game.get("steam_id") or game["id"]) if game else None
            self.active_adapter = game.get("adapter") if game else None
            self.re4_root = re4_root if self.active_adapter == "re4" else None
            self.cs2_key = cs2_key if self.active_adapter == "cs2" else None
            self._reset_signals()

    def accept_vehicle(self, provider, sample, now):
        # Called under self.lock. Do not let another running simulator supply
        # suspension deltas, player speed or triggers for the selected car.
        if not self.enabled or self.mode in ("native", "usb"):
            return False
        if self.restrict_sources:
            if self.active_adapter in ("forza", "assetto", "f1") and provider != self.active_adapter:
                return False
            if self.active_adapter not in ("forza", "assetto", "f1") and self.game_profile != "racing":
                return False
        same = (
            self.telemetry
            and self.vehicle_source == provider
            and sample["car"] == self.telemetry["car"]
        )
        if (
            same
            and sample["active"]
            and self.telemetry["active"]
            and sample["timestamp"] == self.telemetry["timestamp"]
        ):
            return False
        if not same or now - self.forza_at >= 0.75:
            self.forza.reset()
        self.vehicle_source = provider
        self.telemetry = sample
        self.forza_at = now
        return True

    def assetto_loop(self):
        opened = False
        try:
            while not self.stop_event.is_set():
                game_id = self.active_game_id
                if (
                    self.active_adapter != "assetto"
                    or self.mode in ("native", "usb")
                    or not self.enabled
                    or (self.game_profile or self.profile) not in ("racing", "auto")
                ):
                    if opened:
                        self.assetto.close()
                        opened = False
                    self.stop_event.wait(0.18)
                    continue
                now = time.monotonic()
                sample = self.assetto.poll(game_id, now)
                opened = True
                if sample is not None:
                    with self.lock:
                        if self.active_game_id == game_id and self.accept_vehicle(
                            "assetto", sample, now
                        ):
                            self.assetto_samples += 1
                self.stop_event.wait(0.012 if not self.assetto.error else 0.10)
        finally:
            self.assetto.close()

    def poll_re4(self, reader, now):
        # Read off the device thread. A mode switch invalidates any read in flight.
        if not self.enabled or self.mode in ("native", "usb"):
            return
        try:
            events = [normalize_event(item) for item in reader.poll(now)]
        except (OSError, TypeError, ValueError, OverflowError, RecursionError):
            events = [{"game": "re4", "event": "reset"}]
        with self.lock:
            if reader is not self.re4 or not self.enabled or self.mode in ("native", "usb"):
                return
            for event in events:
                if event["game"] == "re4":
                    self.semantic.accept(event, now)

    def select_signals(self, target):
        with self.lock:
            if self.signal_hub is None and target is None:
                return
            if self.signal_hub is None or self.signal_hub.target != target:
                self.equipment.reset()
                report = None
                if target and target.enabled:
                    report = self.reception.setdefault(target.key, Reception())
                self.signal_hub = Session(target, report) if target else None

    def clear_reception(self, key):
        with self.lock:
            if key in self.reception:
                self.reception[key].clear()

    def equipment_id(self):
        hub = self.signal_hub
        if hub and hub.target.equipment_id and self._can_read(hub):
            return hub.target.equipment_id
        return None

    def configure_equipment(self, action, side, category):
        with self.lock:
            self.equipment.control(action, side, category, self.equipment_id(), time.monotonic())
            if self.signal_hub:
                self.signal_hub.equipped = {}
        self.equipment.save(self.lock)

    def _can_read(self, hub):
        return hub.target.enabled and self._in_title(hub)

    def _in_title(self, hub):
        return (
            self.signal_hub is hub
            and self.active_game_id == hub.target.key
            and self.enabled
            and self.restrict_sources
            and self.mode in ("steam", "xinput")
            and self.game_profile in ("auto", "mods")
            and self.device.status.get("connected")
            and not self.stop_event.is_set()
        )

    def poll_title(self, hub):
        # The session object is a generation token. An old read cannot land in
        # another game, a newly connected device or a revoked HUD session.
        with self.lock:
            if not self._can_read(hub):
                return
            token = self.equipment_id()
            sides = self.equipment.sides(token, time.monotonic()) if token else ()
            generation = self.equipment.generation
        started = time.monotonic()
        try:
            batch = hub.poll(started, sides)
            now = time.monotonic()
            with self.lock:
                if not self._can_read(hub):
                    return
                if now - started >= 0.14:
                    hub.clear()
                    hub.reader = None
                    return
                hub.accept(batch, started)
                if token and generation == self.equipment.generation:
                    old_revision = self.equipment.revision
                    self.equipment.observe(hub.reader.icons, token, started)
                    hub.equipped = dict(self.equipment.matches)
                    changed = old_revision != self.equipment.revision
                else:
                    changed = False
            if changed:
                try:
                    self.equipment.save(self.lock)
                except OSError:
                    pass  # The storage error is shown next to the equipment control.
        except Exception:
            # Third-party files can be malformed. Do not expose paths or raw
            # content in diagnostics or interrupt the physical controller thread.
            with self.lock:
                if self.signal_hub is hub:
                    hub.clear()
                    hub.reader = None
                    hub.message = "状态读取失败，已回到普通反馈"
                    hub.unavailable = True

    def poll_pad_focus(self, hub):
        started = time.monotonic()
        try:
            current = bool(hub.foreground())
        except (AttributeError, OSError, ValueError):
            current = False
        with self.lock:
            if not self._in_title(hub):
                return
            now = time.monotonic()
            current = current and now - started < 0.105
            if hub.last_focus != current:
                self.generic = GenericEffects()
                hub.clear()
                hub.reader = None
                hub.last_focus = current
            hub.pad.focus(current, started)

    def game_loop(self):
        while not self.stop_event.is_set():
            hub = self.signal_hub
            if hub is not None and hub.pad and self._in_title(hub):
                self.poll_pad_focus(hub)
                if hub.last_focus and self._can_read(hub):
                    self.poll_title(hub)
                self.stop_event.wait(0.045 if hub.target.enabled else 0.034)
                continue
            if hub is not None and self._can_read(hub):
                self.poll_title(hub)
                self.stop_event.wait(0.20 if hub.unavailable else hub.poll_delay())
                continue
            reader = self.re4
            if reader is not None and self.enabled and self.mode not in ("native", "usb"):
                self.poll_re4(reader, time.monotonic())
                self.stop_event.wait(0.018)
                continue
            if (
                not self.enabled
                or self.mode in ("native", "usb")
                or (self.restrict_sources and self.active_adapter != "cyberpunk")
            ):
                self.stop_event.wait(0.18)
                continue
            sample = self.cyberpunk.read()
            if sample is not None:
                with self.lock:
                    self.cyberpunk.accept(sample, time.monotonic())
            self.stop_event.wait(0.012 if self.cyberpunk.fresh(time.monotonic()) else 0.18)

    def stop(self):
        self.enabled = False
        self.stop_event.set()
        self.receivers.stop()
        self.device.stop()
        for t in self.threads:
            t.join(1)

    def rumble(self, left, right):
        with self.lock:
            self.rumble_levels = (left / 255, right / 255) if self.enabled else (0, 0)
            self.rumble_at = time.monotonic()
            if self.enabled and self.mode == "xinput":
                self.generic.update(
                    self.rumble_levels, self.device.status.get("input", {}), self.rumble_at
                )
            self.rumble_updates += 1

    def thresholds(self):
        with self.lock:
            if self.enabled and self.output.source == "dsx" and time.monotonic() - self.dsx.at < 3:
                return dict(self.dsx.thresholds)
            return {}

    def indicators(self, fx):
        if self.enabled and fx.source == "dsx":
            return self.dsx.mic, self.dsx.leds
        return 0, 4

    def _reset_signals(self):
        self.equipment.reset()
        self.signal_hub = None
        self.re4 = RE4Reader() if self.re4_root else None
        if self.re4:
            self.re4.configure(self.re4_root)
        self.dsx = DsxState()
        self.semantic = SemanticEffects()
        self.cs2 = GameState()
        self.forza = ForzaEffects()
        self.f1 = F1Parser()
        self.vehicle_source = None
        self.telemetry = None
        self.forza_at = 0
        self.cyberpunk.reset_pulses()
        self.preview = None
        self.preview_until = 0
        self.preview_kick = None
        self.audio_frames.clear()
        self.generic = GenericEffects()
        self.rumble_levels = (0, 0)
        self.rumble_at = 0

    def device_released(self):
        with self.lock:
            self._reset_signals()
            self.output = Effect() if self.enabled else self.paused()

    @staticmethod
    def paused():
        return Effect(label="反馈已暂停", source="paused", color=(85, 100, 110))

    def _driving(self, now):
        return self.telemetry is not None and self.telemetry["active"] and now - self.forza_at < 0.75

    def resolve(self, now):
        profile = self.game_profile or self.profile
        if not self.enabled:
            return self.paused()
        if self.mode in ("native", "usb"):
            return Effect(label="游戏直接控制反馈", source="native")
        if self.preview in SHIFT_TESTS and self._driving(now):
            self.preview = None
        if self.preview and now < self.preview_until:
            age = max(0.0, now - self.preview_until + DURATION)
            if self.preview in signal_preview.LABELS:
                return signal_preview.render(self.preview, age)
            if self.preview in elden_online.DEMOS:
                return elden_online.preview(self.preview, age)
            if self.preview in SHIFT_TESTS:
                pedals = self.device.status.get("input") or {}
                if age % SHIFT_PERIOD < SHIFT_AT:
                    self.preview_kick = None
                elif self.preview_kick is None:
                    self.preview_kick = pedals.get("r2", 0) / 255 >= KICK_THROTTLE
                return preview(
                    self.preview,
                    age,
                    shift_mode=self.fh6_shift_mode,
                    shift_strength=self.fh6_shift_strength,
                    shift_grip=self.fh6_shift_grip,
                    pedals=pedals,
                    kick_back=self.preview_kick,
                )
            return preview(self.preview, age)
        self.preview = None
        if profile in ("auto", "mods"):
            hub = self.signal_hub
            if hub and hub.pad and self._in_title(hub):
                if not hub.last_focus:
                    return Effect()
                raw = self.device.status.get("input") or {}
                hud = hub.render(now, self.generic.motors) if self._can_read(hub) else None
                state = hub.state if hub.state and now < hub.expires else {}
                fx = self.generic.render("auto", raw, now, elden_online.APP)
                return hub.pad.render(
                    raw,
                    self.device.input_at,
                    now,
                    self.generic.motors,
                    fx,
                    icons=hub.equipped if state else None,
                    sight=bool(state.get("reticle")),
                    hud=hud,
                    hud_events=hub.pulses if state else (),
                    audio=self.audio_enabled,
                )
            if hub is not None and self._can_read(hub):
                effect = hub.render(now, self.generic.motors)
                if effect is not None:
                    return effect
            cp = (
                None
                if self.restrict_sources and self.active_adapter != "cyberpunk"
                else self.cyberpunk.render(now, self.device.status.get("input", {}), self.road_strength)
            )
            if cp is not None and self.cyberpunk.data["active"]:
                return cp
            event = self.semantic.render(now)
            if event is not None and self.semantic.active(now):
                return event
            dsx = self.dsx.render(now)
            if dsx:
                return dsx
        else:
            cp = event = None
        if profile in ("auto", "racing") and self.telemetry is not None and now - self.forza_at < 0.75:
            # With no game context a standalone Horizon Data Out feed is also
            # supported. Known other titles keep their original shift profiles.
            fh6 = self.vehicle_source in (None, "forza") and self.active_game_id in (None, FH6_ID)
            fx = self.forza.update(
                self.telemetry,
                now,
                self.road_strength,
                shift_mode=self.fh6_shift_mode if fh6 else "release",
                shift_strength=self.fh6_shift_strength,
                shift_grip=self.fh6_shift_grip,
            )
            fx.source = self.vehicle_source or "forza"
            return fx
        if cp is not None:
            return cp
        style = self.game_style if profile == "auto" else profile
        if style not in STYLES:
            style = "free"
        title = self.active_game_id if self.restrict_sources and self.mode == "xinput" else None
        fx = self.generic.render(style, self.device.status.get("input", {}), now, title)
        if self.audio_enabled and fx.source == "idle":
            fx.source = "audio"
            fx.label = "系统音频增强"
        return fx

    def render(self, now):
        with self.lock:
            fx = self.resolve(now)
            fx.amplitude_l *= self.strength
            fx.amplitude_r *= self.strength
            if self.trigger_strength < 1:
                fx.left = scale_trigger(fx.left, self.trigger_strength)
                fx.right = scale_trigger(fx.right, self.trigger_strength)
            self.output = fx
            return fx

    def waveform(self, fx, now):
        if fx.source == "dsx" and "grip_preset" in fx.extra:
            return fx.extra["grip_preset"].chunk(now, fx.amplitude_l)
        with self.lock:
            audio = None
            while self.audio_frames and self.audio_enabled and self.enabled:
                stamp, candidate = self.audio_frames.popleft()
                if now - stamp < 0.12:
                    audio = candidate
                    break
        # Native/telemetry/mod feedback wins; audio is an explicit fallback.
        if fx.source not in ("audio", "idle", "rumble", "preset"):
            audio = None
        if self.signal_hub and self.signal_hub.pad:
            # In this profile an opt-in transient may colour an input.
            # Do not stream continuous desktop audio into the grips.
            audio = None
        out = []
        for i in range(32):
            left_signal = math.sin(self.phase_l) * fx.amplitude_l
            right_signal = math.sin(self.phase_r) * fx.amplitude_r
            self.phase_l = (self.phase_l + 2 * math.pi * fx.frequency_l / 3000) % (2 * math.pi)
            self.phase_r = (self.phase_r + 2 * math.pi * fx.frequency_r / 3000) % (2 * math.pi)
            if audio is not None:
                left_signal += audio[2 * i] * self.strength
                right_signal += audio[2 * i + 1] * self.strength
            out.extend(
                [
                    round(max(-0.8, min(0.8, left_signal)) * 127),
                    round(max(-0.8, min(0.8, right_signal)) * 127),
                ]
            )
        return out

    def audio_loop(self):
        delays = (0.25, 0.75, 1.5, 3.0)
        failures = 0
        while not self.stop_event.is_set():
            if not self.audio_enabled or self.mode in ("native", "usb") or not self.enabled:
                failures = 0
                self.stop_event.wait(0.2)
                continue
            try:
                import numpy as np

                from .audio import load_soundcard, playback_endpoint

                name, loopback = playback_endpoint(load_soundcard())
                with loopback.recorder(samplerate=48000, channels=2, blocksize=2048) as recorder:
                    self.audio_status = "系统音频：" + name
                    started = time.monotonic()
                    freq = np.fft.rfftfreq(2048, 1 / 48000)
                    reject = (freq < 30) | (freq > 350)
                    while (
                        self.audio_enabled
                        and self.enabled
                        and self.mode not in ("native", "usb")
                        and not self.stop_event.is_set()
                    ):
                        data = recorder.record(numframes=2048)
                        if time.monotonic() - started > 2:
                            failures = 0
                        if data.shape != (2048, 2) or not np.isfinite(data).all():
                            raise ValueError("播放设备返回了无效数据")
                        spectrum = np.fft.rfft(data, axis=0)
                        spectrum[reject] = 0
                        low = np.fft.irfft(spectrum, n=len(data), axis=0)[::16]
                        low = np.clip(low * 2, -0.5, 0.5)
                        if float(np.max(np.abs(low))) < 0.008:
                            low[:] = 0
                        with self.lock:
                            if (
                                self.audio_enabled
                                and self.enabled
                                and self.mode not in ("native", "usb")
                            ):
                                stamp = time.monotonic()
                                hub = self.signal_hub
                                if hub and hub.pad and self._in_title(hub):
                                    hub.pad.audio(float(np.sqrt(np.mean(low * low))), stamp)
                                    self.audio_frames.clear()
                                    continue
                                for i in range(0, len(low) - 31, 32):
                                    self.audio_frames.append(
                                        (stamp, low[i : i + 32].reshape(-1).tolist())
                                    )
                self.audio_status = "已关闭"
            except Exception as e:
                with self.lock:
                    self.audio_frames.clear()
                    if not self.audio_enabled or not self.enabled or self.mode in ("native", "usb"):
                        self.audio_status = "已关闭"
                        continue
                    if failures >= len(delays):
                        self.audio_status = "音频不可用：" + str(e)[:150]
                        self.audio_enabled = False
                        self.log(self.audio_status)
                        continue
                    self.audio_status = f"正在重连播放设备 · {failures + 1}/{len(delays)}"
                self.stop_event.wait(delays[failures])
                failures += 1
        self.audio_status = "已停止"

    def test_effect(self, kind):
        if kind not in LABELS and kind not in signal_preview.LABELS and kind not in elden_online.DEMOS:
            raise ValueError("无效的测试项目")
        with self.lock:
            if self.mode in ("native", "usb"):
                raise ValueError("请先切换到 Steam 或 Xbox 模式，再测试手柄")
            if not self.enabled:
                raise ValueError("请先恢复反馈")
            if not self.device.status["connected"]:
                raise ValueError("请先连接手柄")
            if kind in SHIFT_TESTS and self._driving(time.monotonic()):
                raise ValueError("请先暂停驾驶")
            self.preview_kick = None
            if self.signal_hub and self.signal_hub.pad:
                self.signal_hub.pad.reset()
            self.preview = kind
            self.preview_until = time.monotonic() + DURATION
        self.log(
            "手感测试 · "
            + (LABELS.get(kind) or signal_preview.LABELS.get(kind) or elden_online.DEMOS[kind])
        )

    def cancel_test(self):
        with self.lock:
            self.preview = None
            self.preview_until = 0

    def emergency_stop(self, persist=False):
        with self.settings_lock:
            with self.lock:
                self.enabled = False
                self.audio_enabled = False
                self._reset_signals()
                self.output = self.paused()
            if persist:
                try:
                    self.save()
                except OSError:
                    self.log("已在本次运行暂停，配置文件写入失败")
        self.log("已释放自定义反馈")

    def live(self, since=0):
        with self.lock:
            fx = self.output
            return {
                **self.device.monitor.snapshot(self.device.status["input"], since),
                "connected": self.device.status["connected"],
                "source": fx.source,
                "label": fx.label,
                "color": fx.color,
                "left": fx.left[0],
                "right": fx.right[0],
                "test": self.preview,
                "remaining": round(max(0, self.preview_until - time.monotonic()), 3),
            }

    def status(self):
        now = time.monotonic()
        with self.lock:
            return {
                "version": VERSION,
                "mode": self.mode,
                **self.preferences(),
                "device": self.device.snapshot(),
                "test": self.preview,
                "audio_enabled": self.audio_enabled,
                "audio_status": self.audio_status
                if self.audio_enabled or self.audio_status.startswith("音频不可用")
                else "已关闭",
                "effect": {
                    "source": self.output.source,
                    "label": self.output.label,
                    "left": self.output.left.hex(),
                    "right": self.output.right.hex(),
                    "level_l": round(self.output.amplitude_l, 3),
                    "level_r": round(self.output.amplitude_r, 3),
                },
                "telemetry": self.telemetry if now - self.forza_at < 0.75 else None,
                "vehicle_source": self.vehicle_source if now - self.forza_at < 0.75 else None,
                "assetto": {
                    "samples": self.assetto_samples,
                    "error": self.assetto.error,
                    "watching": self.active_adapter == "assetto",
                },
                "sources": self.receivers.snapshot(now),
                "rumble": {
                    "updates": self.rumble_updates,
                    "levels": self.rumble_levels if now - self.rumble_at < 2 else (0, 0),
                },
                "cyberpunk": self.cyberpunk.status(),
                "cs2": self.cs2.status(now),
                "events": self.semantic.snapshot(now),
                "game_signals": self.signal_hub.status(now) if self.signal_hub else None,
                "er_pad": self.signal_hub.pad.status(now, self.mode == "xinput")
                if self.signal_hub and self.signal_hub.pad
                else None,
                "reception": [r.snapshot(k) for k, r in self.reception.items() if r.frames],
                "equipment": self.equipment.status(self.equipment_id(), now),
                "effective_profile": self.game_profile or self.profile,
                "game_style": self.game_style,
                "logs": list(self.logs)[:35],
            }
