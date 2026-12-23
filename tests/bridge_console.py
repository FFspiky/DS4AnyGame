"""Disposable ordinary client of Bridge.SelfTest, never a production backend.

A real Windows client process and broker protocol run through the real router.
The service manager, vDS, HID enumeration, USB/IP, game list and game selection
are simulated. No real game, service, controller or process list is accessed.
"""

import ctypes
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dsany import native, native_usb  # noqa: E402
from dsany.bridge_win import WindowsChannel  # noqa: E402
from dsany.broker import Broker, decode  # noqa: E402
from dsany.engine import Engine  # noqa: E402
from dsany.library import Library  # noqa: E402
from dsany.routing import GameRouter  # noqa: E402


class SimulatedDevices(WindowsChannel):
    def __init__(self, process, pad):
        super().__init__()
        self.pipe = rf"\\.\pipe\DS4AnyGame.Test.{process}"
        self.pid = process
        self.pad = pad
        self.usb = set()
        self.actions = []

    def setup(self, *args):
        raise AssertionError("normal routing must never launch setup")

    def status(self, name=None):
        return self.pid

    def call(self, operation, pid, timeout):
        reply = super().call(operation, pid, timeout)
        if decode(reply)["OK"] and operation in ("A", "D"):
            self.actions.append(operation)
            self.pad.status["connected"] = operation == "D"
            if operation == "A":
                self.usb.add("controller")
            else:
                self.usb.clear()
        return reply

    def query(self, exe, op, *, deadline):
        assert exe.name == "usbip.exe" and op == "port" and deadline
        assert self.usb == {"controller"}
        return "Port 02: in use\n         -> usbip://127.0.0.1:3240/1-1\n"


def simulate(root, pid):
    assert not ctypes.windll.shell32.IsUserAnAdmin()
    engine = Engine(root)
    pad = engine.device
    pad.status.update(connected=True, transport="Bluetooth")
    pad.bt, pad.pid, pad.address = True, 0x0CE6, "02:00:00:00:00:01"
    pad.released.set()
    mock = SimulatedDevices(pid, pad)
    native._execute = mock.query
    native_usb.hid_instances = lambda _: set(mock.usb)
    native_usb._on_virtual_port = lambda name, product, port: (
        name == "controller" and product == pad.pid and port == 2
    )
    broker = Broker(mock)
    bridge = native.NativeBridge(engine, root, broker)
    bridge.directory = root
    bridge.ctl.touch()
    bridge.READY_TIMEOUT = 0.5
    games = [
        dict(store="steam", id=str(i), name=str(i), path=root / str(i), executables=["probe.exe"])
        for i in (2000, 2483190, 3000)
    ]
    cap = {2000: dict(route="native", features=["haptics"], sources=["https://example.org/"])}
    library = Library(root, root=root, scanner=lambda: games, capabilities=cap)
    router = GameRouter(engine, library, bridge, threading.RLock())
    broker.refresh()
    broker.start()
    try:
        for start in (0, 20):
            router.update(2000, start + 1)
            info = bridge.status()
            assert info["via_service"] and info["active"] and not info["admin"], info["error"]
            assert router.route == engine.mode == "native"
            assert mock.usb and not pad.status["connected"]
            router.update(2483190, start + 3)
            assert router.route == "forza" and engine.game_profile == "racing"
            assert not mock.usb and pad.status["connected"] and engine.mode == "steam"
            router.update(3000, start + 5)
            assert router.route == "generic" and engine.mode == "xinput"
            router.update(None, start + 6)
            router.update(None, start + 9)
            assert engine.mode == "steam" and router.route == "idle"
            assert bridge.status()["can_bridge"]
        router.update(2000, 50)
        assert bridge.status()["active"]
    finally:
        router.stop()
        bridge.stop()
        broker.stop()
    assert mock.actions == ["A", "D"] * 3 and not mock.usb
    assert not bridge.status()["registered"] and not bridge.status()["cleanup_pending"]
    print("OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        simulate(Path(tmp), int(sys.argv[1]))
