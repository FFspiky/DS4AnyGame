"""Physical HID owner and optional ViGEm virtual Xbox output."""

import logging
import re
import threading
import time

from .monitor import LiveMonitor
from .protocol import control_report, haptics_report, keepalive_report, parse_input

log = logging.getLogger(__name__)


class XboxOutput:
    def __init__(self, on_rumble):
        import vgamepad as vg

        self.vg = vg
        self.pad = vg.VX360Gamepad()
        self.last = None

        def callback(client, target, large_motor, small_motor, led_number, user_data):
            on_rumble(large_motor, small_motor)

        self.callback = callback
        self.pad.register_notification(callback)

    def update(self, s, thresholds):
        signature = tuple(s[k] for k in ("lx", "ly", "rx", "ry", "l2", "r2", "b0", "b1", "b2")) + tuple(
            sorted(thresholds.items())
        )
        if signature == self.last:
            return
        self.last = signature
        p = self.pad
        p.reset()
        names = ["XUSB_GAMEPAD_X", "XUSB_GAMEPAD_A", "XUSB_GAMEPAD_B", "XUSB_GAMEPAD_Y"]
        for i, name in enumerate(names):
            if s["b0"] & (16 << i):
                p.press_button(getattr(self.vg.XUSB_BUTTON, name))
        mapping = {
            0: "LEFT_SHOULDER",
            1: "RIGHT_SHOULDER",
            4: "BACK",
            5: "START",
            6: "LEFT_THUMB",
            7: "RIGHT_THUMB",
        }
        for bit, name in mapping.items():
            if s["b1"] & (1 << bit):
                p.press_button(getattr(self.vg.XUSB_BUTTON, "XUSB_GAMEPAD_" + name))
        hat = s["b0"] & 15
        for hats, name in [
            ((0, 1, 7), "UP"),
            ((1, 2, 3), "RIGHT"),
            ((3, 4, 5), "DOWN"),
            ((5, 6, 7), "LEFT"),
        ]:
            if hat in hats:
                p.press_button(getattr(self.vg.XUSB_BUTTON, "XUSB_GAMEPAD_DPAD_" + name))
        if s["b2"] & 1:
            p.press_button(self.vg.XUSB_BUTTON.XUSB_GAMEPAD_GUIDE)

        def axis(value, invert=False):
            # Treat the two center codes as neutral. Avoid negating -32768.
            delta = value - (128 if value >= 128 else 127)
            if invert:
                delta = -delta
            return round(delta * (32767 if delta >= 0 else 32768) / 127)

        p.left_joystick(axis(s["lx"]), axis(s["ly"], True))
        p.right_joystick(axis(s["rx"]), axis(s["ry"], True))

        def trigger(v, side):
            threshold = thresholds.get(side, 0)
            return round(max(0, v - threshold) * 255 / max(1, 255 - threshold)) if threshold else v

        p.left_trigger(trigger(s["l2"], 1))
        p.right_trigger(trigger(s["r2"], 2))
        p.update()

    def close(self):
        if self.pad:
            pad, self.pad = self.pad, None
            try:
                pad.reset()
                pad.update()
            finally:
                # vgamepad 0.2.0's destructor also calls unregister when
                # cmp_func is not None. Let it perform this exactly once.
                del pad


KEEPALIVE_SECONDS = 10.0
HAPTIC_PERIOD = 32 / 3000


class DeviceWorker:
    def __init__(self, engine):
        self.engine = engine
        self.stop_event = threading.Event()
        self.released = threading.Event()
        self.released.set()
        self.thread = None
        self.handle = None
        self.xbox = None
        self.seq = self.counter = 0
        self.bt = True
        self.address = None
        self.pid = None
        self.monitor = LiveMonitor()
        self.connected_at = self.last_write = None
        self.input_at = -100.0
        self.status = {
            "connected": False,
            "transport": None,
            "error": None,
            "writes": 0,
            "haptic_packets": 0,
            "input_hz": 0,
            "input": {},
            "xinput": False,
            "keepalives": 0,
            "disconnects": 0,
            "invalid_reports": 0,
            "haptic_gaps": 0,
            "active_gaps": 0,
            "active_max_ms": 0.0,
            "last_disconnect": None,
        }

    def start(self):
        self.thread = threading.Thread(target=self.run, name="DualSense-HID", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(4)

    def snapshot(self):
        since = self.connected_at
        at = self.last_write
        now = time.monotonic()
        return {
            **self.status,
            "connected_seconds": int(now - since) if since is not None else 0,
            "output_age": round(now - at, 2) if at is not None else None,
        }

    def _connect(self):
        import hid

        devices = [
            d
            for d in hid.enumerate(0x054C, 0)
            if d["product_id"] in (0x0CE6, 0x0DF2) and d.get("usage", 5) == 5
        ]

        # Prefer the same physical Bluetooth device after a reconnect. A second
        # device or virtual USB endpoint must not displace a working BT pad.
        def address(item):
            return re.sub("[^A-F0-9]", "", (item.get("serial_number") or "").upper())

        def order(d):
            return (d.get("bus_type") not in (2, 5), address(d) != self.address)

        if not devices:
            return False
        d = min(devices, key=order)
        h = hid.device()
        self.bt = d.get("bus_type") in (2, 5)
        try:
            h.open_path(d["path"])
            h.set_nonblocking(True)
            if self.bt:
                h.get_feature_report(9, 64)
        except Exception:
            h.close()
            raise
        self.handle = h
        self.address = address(d) if self.bt and len(address(d)) == 12 else None
        self.pid = d["product_id"]
        self.connected_at = time.monotonic()
        self.counter = self.seq = 0
        self.monitor.reset()
        self.status.update(
            connected=True,
            transport="Bluetooth" if self.bt else "USB",
            model=d.get("product_string") or "DualSense",
            error=None,
            input={},
            input_hz=0,
            xinput_error=None,
        )
        self.engine.log("手柄已连接 · " + self.status["transport"])
        return True

    def _write(self, data):
        count = self.handle.write(data)
        if count < len(data):
            raise OSError(f"HID 写入不完整 ({count}/{len(data)})")
        self.status["writes"] += 1
        self.seq = (self.seq + 1) & 15
        self.last_write = time.monotonic()

    def _keep_alive(self, now):
        if (
            self.bt
            and self.engine.keep_alive
            and self.last_write is not None
            and now - self.last_write >= KEEPALIVE_SECONDS
        ):
            self._write(keepalive_report(self.seq))
            self.status["keepalives"] += 1

    def _close(self):
        self.input_at = -100.0
        if self.handle:
            try:
                if self.engine.mode != "usb":
                    self._write(
                        control_report(bluetooth=self.bt, sequence=self.seq, legacy_rumble=(0, 0))
                    )
                if self.bt:
                    self._write(haptics_report([0] * 64, self.seq, self.counter))
            except OSError:
                pass
            try:
                self.handle.close()
            except Exception:
                log.exception("HID close failed")
            self.handle = None
        if self.xbox:
            try:
                self.xbox.close()
            except Exception:
                log.exception("XInput cleanup failed")
            self.xbox = None
        self.monitor.reset()
        self.connected_at = self.last_write = None
        self.status.update(
            connected=False, transport=None, xinput=False, input_hz=0, input={}, xinput_error=None
        )
        self.engine.device_released()
        self.released.set()

    def _map(self, now, next_xbox):
        wants_xbox = self.engine.mode == "xinput"
        if wants_xbox and not self.xbox and now >= next_xbox:
            next_xbox = now + 5
            try:
                self.xbox = XboxOutput(self.engine.rumble)
                self.status.update(xinput=True, xinput_error=None)
            except Exception as e:
                self.status["xinput_error"] = str(e)
        if not wants_xbox:
            if self.xbox:
                self.xbox.close()
                self.xbox = None
                self.engine.rumble(0, 0)
            self.status.update(xinput=False, xinput_error=None)
            return 0
        if self.xbox and self.status["input"]:
            self.xbox.update(self.status["input"], self.engine.thresholds())
        return next_xbox

    def _read(self, now):
        count = 0
        for _ in range(12):
            report = self.handle.read(128, timeout_ms=0)
            if not report:
                break
            try:
                state = parse_input(report)
            except ValueError:
                self.status["invalid_reports"] += 1
                continue
            count += 1
            self.status["input"] = state
            self.input_at = now
            self.monitor.observe(state, now)
        return count

    def run(self):
        import ctypes

        ctypes.windll.winmm.timeBeginPeriod(1)
        next_connect = 0
        retry_interval = 1.5
        try:
            while not self.stop_event.is_set():
                now = time.monotonic()
                if self.engine.mode == "native":
                    if self.handle:
                        self._close()
                    self.released.set()
                    self.stop_event.wait(0.05)
                    continue
                if not self.handle:
                    if now < next_connect:
                        self.stop_event.wait(0.1)
                        continue
                    next_connect = now + retry_interval
                    retry_interval = min(1.5, retry_interval * 1.7)
                    self.released.clear()
                    try:
                        if self.engine.mode == "native" or not self._connect():
                            self.released.set()
                            continue
                    except Exception as e:
                        self.released.set()
                        self.status["error"] = str(e)
                        continue
                    retry_interval = 1.5
                    last_input = last_stats = time.monotonic()
                    last_control = None
                    last_control_at = next_haptic = last_haptic_at = last_stream_at = next_xbox = 0
                    input_count = 0
                    was_haptic = last_active = False
                    legacy = (0, 0) if not self.bt else None
                    continue
                try:
                    received = self._read(now)
                    if received:
                        last_input = now
                        input_count += received
                    if now - last_input > 3:
                        raise OSError("手柄输入超时")
                    if now - last_stats >= 1:
                        self.status["input_hz"] = round(input_count / (now - last_stats))
                        input_count = 0
                        last_stats = now
                    next_xbox = self._map(now, next_xbox)
                    fx = self.engine.render(now)
                    if self.engine.mode == "usb":
                        # Keep reading values for the dashboard. Even a neutral
                        # output packet can overwrite a game's own USB effects.
                        last_control = None
                        last_control_at = next_haptic = 0
                        self.stop_event.wait(0.002)
                        continue
                    if now >= next_haptic:
                        samples = self.engine.waveform(fx, now)
                        levels = (max(map(abs, samples[::2])), max(map(abs, samples[1::2])))
                        if self.bt:
                            active = any(levels)
                            if active:
                                if not was_haptic:
                                    self.counter = 0
                                last_haptic_at = now
                            streaming = active or (was_haptic and now - last_haptic_at < 0.25)
                            if streaming:
                                self._write(haptics_report(samples, self.seq, self.counter))
                                interval = self.last_write - last_stream_at
                                if was_haptic and interval > 0.025:
                                    self.status["haptic_gaps"] += 1
                                if last_active and active:
                                    if interval > 0.025:
                                        self.status["active_gaps"] += 1
                                    if interval * 1000 > self.status["active_max_ms"]:
                                        self.status["active_max_ms"] = round(interval * 1000, 2)
                                last_stream_at = self.last_write
                                self.counter = (self.counter + 1) & 255
                                self.status["haptic_packets"] += 1
                            was_haptic = streaming
                            last_active = active
                        else:
                            legacy = tuple(min(255, round(v * 255 / 127)) for v in levels)
                        self.monitor.sample(fx, levels, now)
                        next_haptic = (
                            max(next_haptic + HAPTIC_PERIOD, now + 0.001)
                            if next_haptic
                            else now + HAPTIC_PERIOD
                        )
                    mic, leds = self.engine.indicators(fx)
                    if not self.bt and fx.source == "paused":
                        legacy = (0, 0)
                    signature = (fx.left, fx.right, fx.color, self.engine.enabled, mic, leds, legacy)
                    # Retry newly connected pad settings during its settling period.
                    settling = now - self.connected_at < 2.5 and now - last_control_at > 0.6
                    if signature != last_control or settling:
                        self._write(
                            control_report(
                                fx.left, fx.right, fx.color, self.seq, self.bt, legacy, mic, leds
                            )
                        )
                        last_control = signature
                        last_control_at = now
                    else:
                        self._keep_alive(now)
                    self.stop_event.wait(0.001)
                except Exception as e:
                    if not isinstance(e, OSError):
                        log.exception("HID processing failed")
                    self.status["error"] = str(e)
                    self.status["disconnects"] += 1
                    self.status["last_disconnect"] = time.strftime("%H:%M:%S")
                    self.engine.log("等待手柄重新连接 · " + str(e))
                    self._close()
                    retry_interval = 0.28
                    next_connect = time.monotonic() + retry_interval
        finally:
            self._close()
            ctypes.windll.winmm.timeEndPeriod(1)
