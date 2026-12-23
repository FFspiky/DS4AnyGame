"""Loopback-only UDP receivers with reversible port changes."""

import json
import socket
import time

from .events import decode_event
from .telemetry import parse_forza

PORTS = {"forza": 5301, "f1": 20777, "dsx": 6969, "events": 26761}
LIFETIME = {"forza": 0.75, "f1": 0.75, "events": 1.5, "dsx": 3.0}


class Receivers:
    def __init__(self, engine):
        self.engine = engine
        self.sockets = {}
        self.sources = {name: self._source(port) for name, port in PORTS.items()}
        self.running = False

    @staticmethod
    def _source(port):
        return dict(port=port, packets=0, last_at=0, error=None, bound=False, rejected=0)

    def snapshot(self, now):
        return {
            name: {
                **s,
                "age": round(now - s["last_at"], 2) if s["last_at"] else None,
                "active": bool(s["bound"] and s["last_at"] and now - s["last_at"] < LIFETIME[name]),
            }
            for name, s in self.sources.items()
        }

    def start(self):
        self.running = True
        for name in self.sources:
            try:
                self.bind(name, self.sources[name]["port"])
            except OSError as err:
                self.sources[name]["error"] = f"UDP {self.sources[name]['port']} 无法监听 · {err}"
                self.engine.log(self.sources[name]["error"])

    def stop(self):
        self.running = False
        for sock in list(self.sockets.values()):
            sock.close()

    def bind(self, name, port):
        self.rebind({name: port})

    def rebind(self, changes, commit=None):
        # Reserve all new ports before changing the live sockets or preferences.
        desired = {name: changes.get(name, source["port"]) for name, source in self.sources.items()}
        if len(set(desired.values())) != len(desired):
            raise ValueError("此端口已由另一类游戏数据使用")
        staged = {}
        old = []
        try:
            if self.running:
                for name, port in changes.items():
                    if self.sources[name]["bound"] and self.sources[name]["port"] == port:
                        continue
                    sock = staged[name] = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    sock.bind(("127.0.0.1", port))
                    sock.settimeout(0.2)
            if commit:
                commit()
            with self.engine.lock:
                for name, port in changes.items():
                    if not self.running:
                        self.sources[name]["port"] = port
                    elif name in staged:
                        if name in self.sockets:
                            old.append(self.sockets[name])
                        sock = self.sockets[name] = staged.pop(name)
                        source = self.sources[name] = self._source(port)
                        source["bound"] = True
                        self.engine.thread("UDP-" + name, self.listen, name, sock, source)
        finally:
            for sock in [*old, *staged.values()]:
                sock.close()

    def _reply(self, rejected):
        info = self.engine.device.status
        connected = info["connected"]
        response = {
            "Status": "DS4AnyGame · Legacy UDP compatible",
            "TimeReceived": time.strftime("%Y-%m-%d %H:%M:%S"),
            "isControllerConnected": connected,
            "BatteryLevel": info["input"].get("battery") or 0,
            "Devices": [
                {
                    "Index": 0,
                    "DeviceType": 0,
                    "ConnectionType": 1 if self.engine.device.bt else 0,
                    "IsSupportAT": True,
                    "IsSupportHaptics": True,
                }
            ]
            if connected
            else [],
            "Diagnostics": []
            if not rejected
            else [{"Code": "UnsupportedOrInvalid", "Message": f"{rejected} instruction(s) rejected"}],
        }
        return json.dumps(response).encode()

    def receive(self, name, data, source):
        parsed = (
            parse_forza(data) if name == "forza" else decode_event(data) if name == "events" else None
        )
        e = self.engine
        now = time.monotonic()
        reply = None
        with e.lock:
            if source is not self.sources[name]:
                return None
            if name in ("forza", "f1"):
                if name == "f1":
                    parsed = e.f1.feed(data, now)
                    if parsed is None:
                        source["packets"] += 1
                        source["error"] = None
                        return None
                if not e.accept_vehicle(name, parsed, now):
                    return None
            elif name == "events":
                game = parsed["game"].casefold()
                if game in ("cs2", "re4", "sekiro", "eldenring", "titanfall2", "wukong"):
                    return None  # Reserved for the authenticated GSI and local file readers.
                if (
                    getattr(e, "restrict_sources", False)
                    and game in ("rdr2", "hollowknight", "ror2", "sts1", "sts2")
                    and game != e.active_adapter
                ):
                    return None
                if e.enabled and e.mode not in ("native", "usb"):
                    e.semantic.accept(parsed, now)
            else:
                target = e.dsx
                if not e.enabled or e.mode in ("native", "usb"):
                    from .events import DsxState

                    target = DsxState()
                accepted, rejected = target.accept(data, now)
                source["rejected"] += rejected
                reply = self._reply(rejected)
                if not accepted:
                    source["error"] = "没有可应用的 DSX 指令"
                    return reply
            source["packets"] += 1
            source["last_at"] = now
            source["error"] = None
        return reply

    def listen(self, name, sock, source):
        try:
            while self.running and self.sockets.get(name) is sock:
                try:
                    data, addr = sock.recvfrom(65535)
                except (socket.timeout, ConnectionResetError):
                    continue
                try:
                    reply = self.receive(name, data, source)
                    if reply and addr[1] != source["port"]:
                        try:
                            sock.sendto(reply, addr)
                        except OSError:
                            pass
                except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as err:
                    source["rejected"] += 1
                    source["error"] = str(err)[:180]
        except OSError as err:
            if self.running and self.sockets.get(name) is sock:
                source["error"] = f"接收失败 · {err}"
                self.engine.log(f"{name} 数据接收已停止 · {err}")
        finally:
            sock.close()
            source["bound"] = False
