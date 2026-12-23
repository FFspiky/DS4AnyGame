"""Manual Windows routing acceptance for one idle, already running console.

Default: exercise non-native routes and check the read-only fallback planner
when bridging is unavailable. Only --native arms a game for two broker handoffs.
Add --separate-games for a different fresh executable per route, each closed
before the next starts. No path installs, authorizes or restarts the application.
"""

import argparse
import ctypes
import hashlib
import http.client
import json
import os
import re
import secrets
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
# Self-contained, harmless process that exits as soon as the test closes stdin.
# Build once in a fresh temporary directory and recheck the output each round.
SOURCE = "internal static class RouteProbe { static void Main() { System.Console.ReadLine(); } }"
_DIGESTS = {}
PORT = 26760
PREFERENCES = (
    "enabled",
    "profile",
    "audio_enabled",
    "keep_alive",
    "strength",
    "trigger_strength",
    "road_strength",
    "forza_port",
    "f1_port",
)


class CheckFailed(Exception):
    """Only constant, non-identifying reason codes may go into the report."""


def check(condition, code):
    if not condition:
        raise CheckFailed(code)


def _listener(table):
    # IPv4 MIB_TCPTABLE_OWNER_PID. Address and port are in network byte order.
    row = struct.Struct("<I4s2s10xI")
    count = struct.unpack_from("<I", table)[0]
    check(4 + row.size * count <= len(table), "listener_table")
    owners = set()
    for i in range(count):
        state, ip, port, pid = row.unpack_from(table, 4 + row.size * i)
        if state == 2 and ip == b"\x7f\0\0\x01" and int.from_bytes(port, "big") == PORT:
            owners.add(pid)
    check(len(owners) == 1 and 0 not in owners, "listener_unknown")
    return owners.pop()


def listener_pid():
    # /api/status exposes a random session, but the Windows listener is the
    # independent PID observation. No process handles or elevation are needed.
    query = ctypes.windll.iphlpapi.GetExtendedTcpTable
    size = ctypes.c_uint32()
    table = None
    for _ in range(4):
        result = query(table, ctypes.byref(size), False, 2, 3, 0)  # AF_INET, OWNER_PID_LISTENER
        if result == 0 and table is not None:
            return _listener(table)
        check(result == 122 and 4 <= size.value <= 16_000_000, "listener_query")
        table = ctypes.create_string_buffer(size.value)
    raise CheckFailed("listener_query")


def ordinary_user():
    return os.name == "nt" and not ctypes.windll.shell32.IsUserAnAdmin()


def request(path, body=None, token=None):
    # A fixed loopback connection never follows redirects or uses proxy settings.
    headers = {}
    if body is not None:
        check(path in ("/api/library/add", "/api/library/remove", "/api/routing"), "write_scope")
        headers = {"X-DSAny-Token": token, "Content-Type": "application/json"}
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=50 if body is not None else 10)
    try:
        data = json.dumps(body).encode() if body is not None else None
        conn.request("POST" if data else "GET", path, data, headers)
        response = conn.getresponse()
        check(response.status == 200, "http_error")
        raw = response.read()
        return raw.decode() if path == "/" else json.loads(raw)
    finally:
        conn.close()


class Console:
    def __init__(self):
        check(ordinary_user(), "ordinary_user_required")
        self.pid = listener_pid()
        health = request("/api/health")
        check(health["app"] == "DS4AnyGame" and health["session"], "wrong_console")
        self.session = health["session"]
        self.token = None

    def __call__(self, path="status", body=None):
        check(listener_pid() == self.pid, "client_changed")
        if body is not None and self.token is None:
            match = re.search(r'window\.DSANY_TOKEN\s*=\s*"([A-Za-z0-9_-]+)"', request("/"))
            check(match, "console_auth_missing")
            self.token = match[1]
            self()  # Recheck the session after obtaining the UI token.
        data = request("/api/" + path, body, self.token)
        if path in ("status", "routing"):
            check(data["session"] == self.session and listener_pid() == self.pid, "client_changed")
            check(data["native"]["admin"] is False, "elevated_client")
        return data


def probe_bytes(path):
    check(path.resolve() == path and path.is_file(), "missing_probe")
    payload = path.read_bytes()
    check(hashlib.sha256(payload).hexdigest() == _DIGESTS.get(path), "unexpected_probe")
    return payload


def compile_probe(program):
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    source = program.with_suffix(".cs")
    with source.open("x", encoding="ascii") as fp:
        fp.write(SOURCE)
    subprocess.run(
        [
            compiler,
            "/nologo",
            "/noconfig",
            "/platform:x64",
            "/target:exe",
            "/optimize+",
            f"/out:{program}",
            source,
        ],
        cwd=program.parent,
        check=True,
        capture_output=True,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


@contextmanager
def probe_copy():
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    check(build.resolve() == build, "unexpected_probe_folder")
    with tempfile.TemporaryDirectory(prefix="route-", dir=build) as scratch:
        folder = Path(scratch)
        check(folder.resolve().parent == build, "unexpected_probe_folder")
        program = folder / f"DS4AnyGame.RouteProbe-{secrets.token_hex(10)}.exe"
        compile_probe(program)
        check(program.is_file() and program.resolve() == program, "missing_probe")
        _DIGESTS[program] = hashlib.sha256(program.read_bytes()).hexdigest()
        try:
            yield program
        finally:
            _DIGESTS.pop(program, None)


@contextmanager
def run_probe(program):
    probe_bytes(program)  # Each round must use the same reviewed stdin reader.
    proc = subprocess.Popen(
        [str(program)],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        yield proc
        check(proc.poll() is None, "probe_exited")
    finally:
        try:
            proc.stdin.close()
        finally:
            try:
                rc = proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()  # Only this Popen handle, never a process name or arbitrary PID.
                proc.wait(timeout=4)
                raise CheckFailed("probe_timeout") from None
            check(rc == 0, "probe_exit_error")


def bridge_free(native):
    broker = native.get("broker") or {}
    return (
        native["active"] is False
        and native["registered"] is False
        and native["cleanup_pending"] is False
        and native.get("state") in (None, "idle", "error")
        and not any(broker.get(k) for k in ("cleanup", "busy", "pending"))
    )


def ready(native):
    broker = native.get("broker") or {}
    return (
        bridge_free(native)
        and native.get("can_bridge") is True
        and native["installed"] is True
        and broker.get("ready") is True
        and broker.get("installed") is True
        and broker.get("controller_matches") is True
        and not broker.get("error")
    )


def controller_idle(device):
    # Require fresh reports after a Bluetooth handoff, not just a connected flag.
    pad = device["input"]
    return (
        device["connected"]
        and device["transport"] == "Bluetooth"
        and device["input_hz"] > 0
        and bool(pad)
        and pad["b0"] == 8
        and pad["b1"] == 0
        and not (pad["b2"] & 7)
        and max(pad["l2"], pad["r2"]) <= 8
        and all(abs(pad[k] - 128) <= 32 for k in ("lx", "ly", "rx", "ry"))
        and not pad.get("touch", {}).get("active")
    )


def fallback_plan(s, game):
    """Check the actual planner without arming a live native rule (TOCTOU)."""
    n = s["native"]
    if not (
        n["admin"] is False
        and n.get("can_bridge") is False
        and bridge_free(n)
        and (n.get("broker") or {}).get("ready") is False
        and s["device"]["transport"] == "Bluetooth"
    ):
        return "skipped"
    from dsany.routing import GameRouter

    context = SimpleNamespace(
        engine=SimpleNamespace(mode=s["mode"], device=SimpleNamespace(status=s["device"])),
        bridge=SimpleNamespace(status=lambda: n),
        rules={game["id"]: "native"},
        failed=None,
    )
    requested, route, _, _, error = GameRouter.plan(context, game)
    check((requested, route) == ("native", "generic") and error, "fallback_plan")
    return "planner"


def other_steam_game():
    from dsany.running import steam_id

    return bool(steam_id())


def settings(s):
    return tuple(s.get(k) for k in PREFERENCES)


def library_settings(games):
    return {g["id"]: (g["rule"], g["style"]) for g in games}


def wait_for(read, predicate, timeout):
    deadline = time.monotonic() + timeout
    while True:
        s = read()
        if predicate(s):
            return s
        check(time.monotonic() < deadline, "timeout")
        time.sleep(0.15)


def elapsed(start):
    return round((time.monotonic() - start) * 1000)


class RoutingCheck:
    def __init__(self, client, native, report):
        self.call = client
        self.native = native
        self.report = report
        self.original = None
        self.proc = None
        self.key = self.title = None

    def owns(self, game):
        return (
            game is not None
            and game["id"] == self.key
            and game["title"] == self.title
            and game["store"] == "local"
        )

    def entry(self, games):
        rows = [g for g in games if g["id"] == self.key]
        if not rows:
            return None
        check(len(rows) == 1 and self.owns(rows[0]) and rows[0]["custom"] is True, "entry_conflict")
        return rows[0]

    def observe(self):
        s = self.call()
        r = s["routing"]
        check(r["game"] is None or self.owns(r["game"]), "other_game")
        check(not other_steam_game(), "other_game")
        check(
            s["profile"] == "auto"
            and s["enabled"]
            and not s["audio_enabled"]
            and r["enabled"]
            and not r["manual"],
            "automatic_required",
        )
        check(self.original is None or settings(s) == self.original, "preferences_changed")
        check(
            not any(x["active"] for x in s["sources"].values())
            and not s["cyberpunk"]["active"]
            and not s.get("assetto", {}).get("watching")
            and not any(s["rumble"]["levels"])
            and s["effect"]["source"] in ("idle", "preset", "native"),
            "other_source",
        )
        if not self.native:
            check(s["mode"] != "native" and bridge_free(s["native"]), "unexpected_bridge")
        if self.proc is not None:
            check(self.proc.poll() is None, "probe_exited")
        return s

    def idle(self, s):
        return (
            s["routing"]["game"] is None
            and s["routing"]["route"] == "idle"
            and s["mode"] == "steam"
            and s["effective_profile"] == s["game_style"] == "auto"
            and s["effect"]["source"] == "idle"
            and not s["device"]["xinput"]
            and controller_idle(s["device"])
            and bridge_free(s["native"])
        )

    def preflight(self):
        s = self.observe()
        if self.native:
            check(ready(s["native"]), "broker_not_ready")
        check(self.idle(s), "idle_bluetooth_required")
        return s

    def matches(self, s, route, style):
        r, d, n = s["routing"], s["device"], s["native"]
        if route == "native" and r["game"] and r["requested"] == route:
            check(r["route"] not in ("generic", "usb", "steam"), "native_fell_back")
        if not r["game"] or r["route"] != route or r["requested"] != route or r["error"]:
            return False
        if route == "native":
            # active is issued only after the USB endpoint is verified. A
            # pending registration or a mode label is not evidence of success.
            return (
                s["mode"] == "native"
                and n["active"] is True
                and n.get("via_service") is True
                and n["registered"] is True
                and not n["cleanup_pending"]
                and not d["xinput"]
                and not d["connected"]
            )
        profile = {"forza": "racing", "plugin": "mods"}.get(route, "auto")
        xbox = route == "generic"
        trigger = "25" if style == "pistol" and s["trigger_strength"] > 0 else "05"
        return (
            s["mode"] == ("xinput" if xbox else "steam")
            and d["xinput"] == xbox
            and s["effective_profile"] == profile
            and s["game_style"] == style
            and s["effect"]["right"].startswith(trigger)
            and controller_idle(d)
            and bridge_free(n)
            and (not self.native or ready(n))
        )

    def set_rule(self, route, style="auto"):
        entry = self.entry(self.call("library")["games"])
        check(entry is not None and entry["route"] == "generic", "entry_changed")
        if route == "native":
            check(self.native and self.proc is None, "native_not_armed")
            self.preflight()
        else:
            s = self.observe()
            check(self.proc is not None and s["routing"]["game"], "probe_not_current")
            if self.native and route == "forza":
                check(self.matches(s, "native", "auto"), "native_unstable")
        self.call("routing", {"key": self.key, "route": route, "style": style})

    def standalone(self, program, route):
        # No route changes while the probe is running. Only the real process
        # watcher can enter this route and restore the previous input mode.
        self.report["stage"] = "arm"
        metrics = {"route": route}
        self.report["rounds"].append(metrics)
        self.preflight()
        check(self.proc is None and (route != "native" or self.native), "native_not_armed")
        if route != "generic":
            self.call("routing", {"key": self.key, "route": route, "style": "auto"})
        armed = self.entry(self.call("library")["games"])
        check(
            armed
            and armed["route"] == "generic"
            and armed["style"] == "auto"
            and armed["rule"] == ("auto" if route == "generic" else route),
            "unexpected_rule",
        )
        self.preflight()
        self.report["stage"] = route
        start = time.monotonic()
        with run_probe(program) as proc:
            self.proc = proc
            wait_for(
                self.observe, lambda s: self.matches(s, route, "auto"), 50 if route == "native" else 12
            )
            metrics["enter_ms"] = elapsed(start)
            # Cross at least one game detection interval and a native lease poll.
            time.sleep(2 if route == "native" else 1)
            check(self.matches(self.observe(), route, "auto"), "route_unstable")
            if route == "native":
                metrics.update(verified_usb=True, via_service=True)
            self.report["stage"] = "exit"
            start = time.monotonic()
        self.proc = None
        wait_for(self.observe, lambda s: self.idle(s) and (not self.native or ready(s["native"])), 35)
        metrics.update(restore_ms=elapsed(start), bluetooth_restored=True)

    def cycle(self, program, game):
        metrics = {}
        self.report["rounds"].append(metrics)
        first = "native" if self.native else "generic"
        self.report["stage"] = "arm"
        if self.native:
            # Preselect the rule on a stopped, isolated exe. Only the normal
            # process watcher may initiate the handoff.
            self.set_rule("native")
        armed = self.entry(self.call("library")["games"])
        check(
            armed
            and armed["route"] == "generic"
            and armed["style"] == "auto"
            and armed["rule"] == ("native" if self.native else "auto"),
            "unexpected_rule",
        )
        self.preflight()
        start = time.monotonic()
        with run_probe(program) as proc:
            self.proc = proc
            self.report["stage"] = first
            s = wait_for(
                self.observe, lambda x: self.matches(x, first, "auto"), 50 if self.native else 12
            )
            metrics[first + "_ms"] = elapsed(start)
            if self.native:
                time.sleep(0.3)
                check(self.matches(self.observe(), "native", "auto"), "native_unstable")
                metrics["verified_usb"] = True
                metrics["via_service"] = True
                routes = [("forza", "auto"), ("generic", "auto")]
            else:
                self.report["fallback"] = fallback_plan(s, game)
                routes = [
                    ("generic", "pistol"),
                    ("forza", "auto"),
                    ("plugin", "auto"),
                    ("steam", "auto"),
                    ("generic", "pistol"),
                ]
            for route, style in routes:
                self.report["stage"] = route
                start = time.monotonic()
                self.set_rule(route, style)
                wait_for(
                    self.observe,
                    lambda x, r=route, st=style: self.matches(x, r, st),
                    35 if route == "forza" else 12,
                )
                metrics.setdefault(route + "_ms", elapsed(start))
            self.report["stage"] = "exit"
            start = time.monotonic()
        self.proc = None
        wait_for(self.observe, lambda s: self.idle(s) and (not self.native or ready(s["native"])), 20)
        metrics["restore_ms"] = elapsed(start)
        metrics["bluetooth_restored"] = True

    def remove(self):
        # library/remove clears only this entry's route and style. Even on
        # failure never force a global mode, change preferences or stop a game.
        self.proc = None
        for attempt in range(3):
            try:
                wait_for(self.call, lambda s: not self.owns(s["routing"]["game"]), 40)
                games = self.call("library")["games"]
                if self.entry(games) is not None:
                    games = self.call("library/remove", {"key": self.key})["games"]
                check(self.entry(games) is None, "entry_not_removed")
                self.report["removed"] = True
                check(self.before == library_settings(games), "library_changed")
                return
            except (OSError, http.client.HTTPException, json.JSONDecodeError, CheckFailed) as exc:
                if attempt == 2 or (isinstance(exc, CheckFailed) and str(exc) != "http_error"):
                    raise
                time.sleep(0.25)

    def run(self, separate=False):
        s = self.preflight()
        self.original = settings(s)
        if re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}", s.get("version", "")):
            self.report["version"] = s["version"]
        # Let the 0.8 s automatic watcher observe a game already starting up.
        time.sleep(1)
        self.preflight()
        self.before = library_settings(self.call("library")["games"])
        self.seen = set()
        if separate:
            routes = ("native", "forza", "generic") if self.native else ("forza", "plugin", "generic")
            # A new temporary folder, compiled image and game ID for each start.
            for route in routes * (2 if self.native else 1):
                self.run_game(route)
        else:
            self.run_game(None)
        self.report.update(passed=True, stage="done")

    def run_game(self, route):
        self.report.update(stage="probe", restored=False, same_client=False)
        with probe_copy() as program:
            self.title = program.stem
            # Match dsany.local_games._entry even if the add response is lost.
            self.key = 10_000_000_000 + zlib.crc32(str(program).casefold().encode())
            check(self.key not in self.before and self.key not in self.seen, "entry_conflict")
            self.seen.add(self.key)
            self.preflight()
            self.report["stage"] = "register"
            self.report["removed"] = False
            completed = False
            try:
                result = self.call("library/add", {"path": str(program), "title": self.title})
                game = self.entry(result["games"])
                check(
                    result["selected"] == self.key
                    and game is not None
                    and game["rule"] == game["style"] == "auto"
                    and game["route"] == "generic"
                    and game["adapter"] is None,
                    "unexpected_entry",
                )
                if route:
                    self.standalone(program, route)
                else:
                    for _ in range(2 if self.native else 1):
                        self.cycle(program, game)
                self.report["stage"] = "remove"
                completed = True
            finally:
                # Preserve the original failure even if recovery cannot be
                # confirmed, e.g. the user opened another game or changed client.
                try:
                    self.remove()
                    wait_for(self.observe, self.idle, 20)
                    self.report.update(same_client=True, restored=True)
                except Exception:
                    if completed:
                        raise


def verify(native=False, separate=False):
    report = {
        "native": native,
        "separate_games": separate,
        "passed": False,
        "stage": "preflight",
        "rounds": [],
        "same_client": False,
        "restored": False,
    }
    try:
        RoutingCheck(Console(), native, report).run(separate)
    except CheckFailed as exc:
        report["failure"] = str(exc)
    except KeyboardInterrupt:
        report["failure"] = "interrupted"
    except Exception:
        # Network failures and OSError text can contain a machine path or token.
        report["failure"] = "client_or_probe_error"
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--native", action="store_true", help="Perform two real broker handoffs")
    parser.add_argument(
        "--separate-games", action="store_true", help="Start and exit a fresh test process per route"
    )
    args = parser.parse_args(argv)
    report = verify(args.native, args.separate_games)
    payload = json.dumps(report, ensure_ascii=True, indent=2)
    suffix = "games" if args.separate_games else "smoke"
    name = ("route-native-" if args.native else "route-") + suffix + ".json"
    print(payload)
    try:
        folder = ROOT / "runtime"
        folder.mkdir(exist_ok=True)
        (folder / name).write_text(payload + "\n", encoding="utf-8")
    except OSError:
        return 2
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
