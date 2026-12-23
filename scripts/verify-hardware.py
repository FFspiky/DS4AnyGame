"""Opt-in bench test. Run with the connected pad resting on a table and no game running.

The service remains the sole HID writer. An extra read-only handle measures
accelerometer activity independently of the server's output counters.
"""

import ctypes
import json
import math
import re
import socket
import struct
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dsany.protocol import parse_input  # noqa: E402 - project root added above for standalone scripts

URL = "http://127.0.0.1:26760"


def read(url):
    with urllib.request.urlopen(url, timeout=4) as response:
        return response.read()


def get(path="status"):
    return json.loads(read(URL + "/api/" + path))


class Bench:
    def __init__(self):
        self.token = json.loads(re.search(r'window.DSANY_TOKEN=("[^"]+")', read(URL).decode())[1])
        self.original = get()
        self.results = {
            "version": self.original["version"],
            "started": time.strftime("%Y-%m-%d %H:%M:%S"),
            "before": self.info(self.original),
        }
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sensor = None

    @staticmethod
    def info(s):
        d = s["device"]
        return {
            k: d.get(k)
            for k in (
                "connected",
                "transport",
                "connected_seconds",
                "input_hz",
                "writes",
                "haptic_packets",
                "keepalives",
                "invalid_reports",
                "disconnects",
                "haptic_gaps",
                "active_gaps",
                "active_max_ms",
            )
        }

    def post(self, path, body=None):
        req = urllib.request.Request(
            URL + "/api/" + path,
            data=json.dumps(body or {}).encode(),
            headers={"X-DSAny-Token": self.token, "Content-Type": "application/json"},
        )
        return json.loads(read(req))

    def check(self):
        s = self.original
        if s["mode"] != "steam" or not s["enabled"] or s["audio_enabled"] or s["profile"] != "auto":
            raise RuntimeError(
                "Bench requires Steam mode, auto profile, audio off and feedback enabled"
            )
        if not s["device"]["connected"] or s["device"]["transport"] != "Bluetooth":
            raise RuntimeError("Bluetooth controller required")
        if s.get("routing", {}).get("game"):
            raise RuntimeError("Exit the active game before testing")
        if (
            any(x["active"] for x in s["sources"].values())
            or s["cyberpunk"]["active"]
            or s["effect"]["source"] != "idle"
        ):
            raise RuntimeError("An active game source or effect was detected")
        if not all(x["bound"] for x in s["sources"].values()):
            raise RuntimeError("A UDP receiver was unavailable")

    def sensor_open(self):
        import hid

        devices = [
            d
            for d in hid.enumerate(0x54C, 0)
            if d["product_id"] in (0xCE6, 0xDF2) and d.get("usage") == 5 and d.get("bus_type") in (2, 5)
        ]
        if len(devices) == 1:
            candidate = hid.device()
            try:
                candidate.open_path(devices[0]["path"])
                candidate.set_nonblocking(False)
                self.sensor = candidate
            except OSError:
                candidate.close()
        if not self.sensor:
            self.results["accelerometer"] = (
                "Not sampled (HID unavailable or more than one physical device)"
            )

    def measure(self, seconds):
        # Difference RMS isolates the motor response from gravity, in raw IMU counts.
        if not self.sensor:
            time.sleep(seconds)
            return None
        diffs = [0.0, 0.0, 0.0]
        last = None
        n = 0
        clock = time.monotonic
        start = clock()
        while clock() - start < seconds:
            packet = self.sensor.read(128, timeout_ms=16)
            try:
                state = parse_input(packet)
            except ValueError:
                continue
            if clock() - start < 0.115:
                continue  # settle and drain queued reports
            if last:
                for i in range(3):
                    diffs[i] += (state["accel"][i] - last[i]) ** 2
                n += 1
            last = state["accel"]
        if n < 20:
            return {"n": n, "rms": None}
        return {
            "n": n,
            "rms": round(math.sqrt(sum(diffs) / n), 2),
            "axis_rms": [round(math.sqrt(d / n), 2) for d in diffs],
        }

    def test_channels(self):
        self.sensor_open()
        data = self.results["channels"] = {"rest": self.measure(0.62)}
        for name in ("haptic_left", "haptic_right", "left", "right"):
            state = get()
            if state["routing"]["game"] or state["effect"]["source"] != "idle":
                raise RuntimeError("Another session became active")
            before = state["device"]
            self.post("test", {"kind": name})
            readout = self.measure(0.58 if name.startswith("haptic_") else 0.28)
            current = get()
            after = current["device"]
            live = get("live")
            self.post("test/cancel")
            metrics = {
                "sensor": readout,
                "writes": after["writes"] - before["writes"],
                "haptic_packets": after["haptic_packets"] - before["haptic_packets"],
                "trigger_codes": [live["left"], live["right"]],
                "peaks": [
                    max((p[i] for p in live["points"] if live["t"] - p[0] < 150), default=0)
                    for i in (1, 2)
                ],
            }
            data[name] = metrics
            assert current["effect"]["source"] == "test" and metrics["writes"] > 0
            if name.startswith("haptic_"):
                side = int(name == "haptic_right")
                assert metrics["haptic_packets"] > 20
                assert metrics["peaks"][side] > 0 and metrics["peaks"][1 - side] == 0
            else:
                assert metrics["trigger_codes"] == ([0x21, 5] if name == "left" else [5, 0x25])
            time.sleep(0.4)
            assert get()["effect"]["source"] == "idle"
        data["after"] = self.measure(0.5)
        if self.sensor:
            rest = max(data[k]["rms"] or 0 for k in ("rest", "after"))
            data["response_above_noise"] = bool(
                rest > 0
                and all(
                    (data[k]["sensor"]["rms"] or 0) > rest * 2 for k in ("haptic_left", "haptic_right")
                )
            )
            assert data["response_above_noise"], (
                "Place controller on a stable surface and check physical outputs"
            )
        if self.sensor:
            self.sensor.close()
            self.sensor = None

    def send(self, name, body):
        packet = body if isinstance(body, (bytes, bytearray)) else json.dumps(body).encode()
        self.sock.sendto(packet, ("127.0.0.1", self.original["sources"][name]["port"]))

    def test_udp(self):
        p = bytearray(324)
        struct.pack_into("<i", p, 0, 1)
        for offset, value in [(8, 8000), (12, 800), (16, 4000), (256, 20), (264, 350)]:
            struct.pack_into("<f", p, offset, value)
        p[315] = 180
        p[316] = 0
        p[319] = 3
        p[212] = 1
        before = get()["device"]
        for i in range(24):
            struct.pack_into("<I", p, 4, 20 * (i + 1))
            if i == 12:
                p[319] = 4
            struct.pack_into("<f", p, 68, 0.75 if i == 22 else 0.4)
            self.send("forza", p)
            time.sleep(0.02)
            if i == 13:
                shift = get()["effect"]
        s = get()
        assert s["effect"]["source"] == "forza" and "换挡" in shift["label"]
        assert s["device"]["haptic_packets"] > before["haptic_packets"]
        assert s["effect"]["level_l"] > s["effect"]["level_r"]
        time.sleep(0.85)
        assert get()["effect"]["source"] == "idle"
        self.results["forza_replay"] = {
            "shift": shift["label"],
            "one_sided_bump": [s["effect"]["level_l"], s["effect"]["level_r"]],
            "timeout_release": True,
        }
        self.send(
            "events", {"game": "Bench", "event": "bow_draw", "weapon": "bow", "draw": 0.81, "aim": 1}
        )
        time.sleep(0.07)
        assert get("live")["right"] == 0x22
        self.send(
            "events", {"game": "Bench", "event": "bow_release", "duration_ms": 180, "intensity": 0.48}
        )
        time.sleep(0.05)
        s = get()["effect"]
        assert s["right"].startswith("05") and s["level_r"] > 0
        self.send("events", {"game": "Bench", "event": "state", "weapon": "rifle", "aim": 1})
        self.send("events", {"game": "Bench", "event": "fire", "duration_ms": 180})
        time.sleep(0.05)
        assert get("live")["right"] == 0x26
        self.send("events", {"game": "Bench", "event": "reset"})
        self.send("dsx", {"instructions": [{"type": 0, "parameters": []}]})
        self.sock.settimeout(1)
        reply = json.loads(self.sock.recv(8192))
        assert reply["isControllerConnected"]
        time.sleep(0.05)
        assert get()["effect"]["source"] == "idle"
        self.results["events_replay"] = {
            "draw_release": True,
            "fire": True,
            "dsx_status_yields_to_idle": True,
        }

    def test_extra_adapters(self):
        # Minimal F1 25 player slot 0 car telemetry stream. Disabled gameplay
        # and stale-packet release also have offline test coverage.
        p = bytearray(1352)
        struct.pack_into("<HBBBBBQ", p, 0, 2025, 25, 1, 0, 1, 6, 999)
        p[28] = 255
        struct.pack_into("<HfffBbHBB", p, 29, 145, 0.6, -0.4, 0.0, 0, 4, 11500, 0, 63)
        p[87] = 1  # front left kerb, EA order RL RR FL FR
        for i in range(1, 15):
            struct.pack_into("<fII", p, 15, i / 60, i, i)
            self.send("f1", p)
            time.sleep(0.017)
        sample = get()
        assert sample["effect"]["source"] == "f1" and sample["telemetry"]["speed"] == 145
        assert sample["effect"]["level_l"] > sample["effect"]["level_r"]
        time.sleep(0.84)
        assert get()["effect"]["source"] == "idle"
        self.send(
            "events",
            {
                "game": "hollowknight",
                "event": "melee",
                "weapon": "nail",
                "side": "right",
                "duration_ms": 185,
            },
        )
        time.sleep(0.08)
        cut = get()["effect"]
        assert (
            cut["source"] == "events"
            and "挥击" in cut["label"]
            and cut["level_r"] > 0
            and not cut["level_l"]
        )
        self.send("events", {"game": "hollowknight", "event": "reset"})
        time.sleep(0.05)
        assert get()["effect"]["source"] == "idle"
        self.results["extra_replay"] = {"f1": sample["effect"]["label"], "hollowknight": cut["label"]}

    def test_xinput(self):
        xi = ctypes.WinDLL("xinput1_4.dll")

        class Vibration(ctypes.Structure):
            _fields_ = [("left", ctypes.c_ushort), ("right", ctypes.c_ushort)]

        def slots():
            return {i for i in range(4) if xi.XInputGetState(i, ctypes.create_string_buffer(16)) == 0}

        initial = slots()
        self.post("mode", {"mode": "xinput"})
        time.sleep(0.7)
        s = get()
        assert s["device"]["xinput"], s["device"].get("xinput_error")
        new = slots() - initial
        if len(new) != 1:
            self.results["xinput"] = {"new_slots": len(new), "skipped": "ambiguous slot assignment"}
            return
        slot = next(iter(new))
        try:
            for _ in range(16):
                assert xi.XInputSetState(slot, ctypes.byref(Vibration(11000, 16000))) == 0
                time.sleep(0.018)
            during = get()
        finally:
            xi.XInputSetState(slot, ctypes.byref(Vibration(0, 0)))
        report = {
            "new_slot": slot,
            "levels": during["rumble"]["levels"],
            "packets": during["device"]["haptic_packets"] - s["device"]["haptic_packets"],
            "updates": during["rumble"]["updates"] - s["rumble"]["updates"],
        }
        self.results["xinput"] = report
        assert report["updates"] > 0 and report["packets"] > 0 and min(report["levels"]) > 0
        assert during["effect"]["source"] == "rumble"
        time.sleep(0.25)
        assert get()["effect"]["source"] == "idle"

    def run(self):
        self.check()
        try:
            self.test_channels()
            self.test_udp()
            self.test_extra_adapters()
            self.test_xinput()
            self.results["passed"] = True
        except Exception:
            self.results["passed"] = False
            raise
        finally:
            if self.sensor:
                self.sensor.close()
            self.sock.close()
            self.post("test/cancel")
            self.post("mode", {"mode": self.original["mode"]})
            time.sleep(0.6)
            final = get()
            self.results["after"] = self.info(final)
            slot = self.results.get("xinput", {}).get("new_slot")
            if slot is not None:
                xi = ctypes.WinDLL("xinput1_4.dll")
                self.results["xinput"]["slot_released"] = (
                    xi.XInputGetState(slot, ctypes.create_string_buffer(16)) != 0
                )
                assert self.results["xinput"]["slot_released"]
            self.results["restored"] = (
                final["mode"] == self.original["mode"]
                and final["effect"]["source"] == "idle"
                and not final["device"]["xinput"]
            )
            payload = json.dumps(self.results, ensure_ascii=False, indent=2)
            (ROOT / "runtime" / ("bench-" + time.strftime("%Y%m%d-%H%M%S") + ".json")).write_text(
                payload, "utf-8"
            )
            print(payload)
            assert self.results["restored"] and final["device"]["connected"]


if __name__ == "__main__":
    Bench().run()
