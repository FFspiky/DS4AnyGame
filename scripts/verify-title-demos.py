"""Opt-in bench. Check synthetic title effects on an idle Bluetooth controller.

Keep the pad stationary on a table. No game or third-party mod needs to be running.
It never posts a mode or settings change, touches a game, or enables HUD reading.
"""

import json
import runpy
import time
from pathlib import Path

helpers = runpy.run_path(str(Path(__file__).with_name("verify-hardware.py")))
get = helpers["get"]


def run():
    bench = helpers["Bench"]()
    bench.check()
    baseline = bench.original
    assert baseline["strength"] > 0
    assert not baseline.get("game_signals")
    demos = {}
    try:
        bench.sensor_open()
        rest = bench.measure(0.60)
        if not rest or not rest["rms"]:
            raise RuntimeError("No independent sensor sample. Check the physical controller.")
        titles = ("sekiro", "eldenring", "wukong", "titanfall2")
        for tag in (*titles, *(name + "_extra" for name in titles), "sekiro_combat"):
            state = get()
            if (
                state["session"] != baseline["session"]
                or state["mode"] != "steam"
                or state["routing"]["game"]
                or state["effect"]["source"] != "idle"
                or not state["device"]["connected"]
            ):
                raise RuntimeError("Another session became active")
            before = state["device"]
            kind = "demo_" + tag
            bench.post("test", {"kind": kind})
            activity = bench.measure(1.45)
            time.sleep(0.27)
            status = get()
            after = status["device"]
            assert status["reception"] == baseline["reception"]
            row = demos[tag] = {
                "samples": activity["n"],
                "rms": activity["rms"],
                "packets": after["haptic_packets"] - before["haptic_packets"],
                "gaps": after["active_gaps"] - before["active_gaps"],
                "released": status["effect"]["source"] == "idle" and not status["game_signals"],
            }
            assert row["packets"] > 0 and row["released"], tag
            assert row["rms"] is not None and row["rms"] > rest["rms"] * 1.7, tag
        end = bench.measure(0.5)
        report = dict(version=baseline["version"], demos=demos, idle=rest["rms"], end=end["rms"])
        return report
    finally:
        if bench.sensor:
            bench.sensor.close()
        bench.sock.close()
        current = get()
        if (
            current["session"] == baseline["session"]
            and not current["routing"]["game"]
            and (get("live").get("test") or "").startswith("demo_")
        ):
            bench.post("test/cancel")


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
