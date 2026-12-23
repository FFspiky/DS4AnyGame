"""Local simulation only. No console, process, controller, network or disk writes."""

import copy
import ctypes
import importlib.util
import json
import struct
import subprocess
import zlib
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

spec = importlib.util.spec_from_file_location(
    "verify_routing", Path(__file__).resolve().parents[1] / "scripts/verify-routing.py"
)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)

TOKEN = "NEVER_log-token"
SESSION = "PRIVATE_session"
PID = 19876543
PROBE = Path("local-private") / "DS4AnyGame.RouteProbe-unique.exe"
KEY = 10_000_000_000 + zlib.crc32(str(PROBE).casefold().encode())
OTHER = dict(id=77, title="Private game", store="local", custom=True, rule="native", style="bow")


class Simulator:
    def __init__(self):
        self.clock = 0
        self.pid = PID
        self.steam = False
        self.ordinary = True
        self.posts = []
        self.files = self.starts = self.stops = self.killed = 0
        self.games = [OTHER.copy()]
        self.issue = ""
        self.transition_at = None
        self.exit_at = None
        self.live = False
        self.separate = False
        self.broker = dict(
            installed=True,
            ready=True,
            setup_ready=True,
            controller_matches=True,
            cleanup=False,
            busy=False,
            state="idle",
            error=None,
            pending=False,
            version="1",
        )
        self.native = dict(
            admin=False,
            installed=True,
            active=False,
            registered=False,
            cleanup_pending=False,
            can_bridge=True,
            broker=self.broker,
            state="idle",
        )
        self.pad = dict(lx=128, ly=128, rx=128, ry=128, l2=0, r2=0, b0=8, b1=0, b2=0)
        self.device = dict(
            connected=True,
            transport="Bluetooth",
            xinput=False,
            input_hz=240,
            input=self.pad,
        )
        self.routing = dict(
            enabled=True,
            game=None,
            manual=False,
            requested="idle",
            route="idle",
            error=None,
        )
        self.s = dict(
            version="0.3.0",
            session=SESSION,
            native=self.native,
            device=self.device,
            mode="steam",
            enabled=True,
            profile="auto",
            audio_enabled=False,
            effective_profile="auto",
            game_style="auto",
            trigger_strength=1,
            effect={"source": "idle", "right": "05"},
            routing=self.routing,
            sources={"forza": {"active": False}},
            cyberpunk={"active": False},
            rumble={"levels": [0, 0]},
            logs=[TOKEN, "C:/private/DontPrint"],
        )

    def update(self, route, style="auto"):
        native = route == "native"
        xbox = route == "generic"
        if not xbox:
            style = "auto"
        self.s.update(
            mode="native" if native else "xinput" if xbox else "steam",
            effective_profile={"forza": "racing", "plugin": "mods"}.get(route, "auto"),
            game_style=style,
            effect=dict(
                right="25" if style == "pistol" and self.s["trigger_strength"] else "05",
                source="preset" if style == "pistol" else "idle",
            ),
        )
        self.routing.update(
            game=None if route == "idle" else self.games[-1].copy(),
            route=route,
            requested=route,
        )
        self.device.update(
            xinput=xbox,
            connected=not native,
            input_hz=0 if native else 240,
            transport=None if native else "Bluetooth",
            input={} if native else self.pad,
        )
        self.native.update(
            active=False,
            registered=native,
            via_service=native and self.issue != "legacy",
            state="verifying" if native else "idle",
        )
        self.transition_at = None
        if native:
            self.broker.update(busy=True, ready=False)
            self.transition_at = self.clock + 0.45
        elif route == "forza" and self.broker["busy"]:
            # The logical route can change long before HID reports resume.
            self.broker.update(cleanup=True)
            self.device["input_hz"] = 0
            self.transition_at = self.clock + 0.45
        elif route == "idle" and self.native.get("can_bridge"):
            self.broker.update(busy=False, ready=True, cleanup=False)

    def status(self):
        if self.exit_at is not None and self.clock >= self.exit_at:
            self.exit_at = None
            self.update("idle")
        if self.transition_at is not None and self.clock >= self.transition_at:
            self.transition_at = None
            if self.routing["route"] == "native":
                if self.issue != "unverified":
                    self.native.update(active=True, state="active")
                if self.issue == "other":
                    self.routing["game"] = OTHER.copy()
                if self.issue == "pid":
                    self.pid += 1
                if self.issue == "session":
                    self.s["session"] = "different"
                if self.issue == "elevated":
                    self.native["admin"] = True
            else:
                self.broker.update(busy=False, ready=True, cleanup=self.issue == "cleanup")
                if self.issue != "no_input":
                    self.device["input_hz"] = 240
                if self.issue == "registered":
                    self.native["registered"] = True
                if self.issue == "wrong_profile":
                    self.s["effective_profile"] = "auto"
        return copy.deepcopy(self.s)

    def request(self, path, body=None, token=None):
        if path == "/api/health":
            return {"app": "DS4AnyGame", "session": SESSION}
        if path == "/":
            return f'<script>window.DSANY_TOKEN="{TOKEN}"</script>'
        if path == "/api/status":
            return self.status()
        if path == "/api/library":
            return {"games": copy.deepcopy(self.games)}
        assert body and token == TOKEN
        self.posts.append((path, body.copy()))
        if path == "/api/library/add":
            assert body == {"path": str(PROBE), "title": PROBE.stem}
            self.games.append(
                dict(
                    id=KEY,
                    title=PROBE.stem,
                    store="local",
                    custom=True,
                    route="generic",
                    style="auto",
                    rule="auto",
                    adapter=None,
                    adapter_ready=False,
                )
            )
            if self.issue == "lost_add":
                raise OSError(f"{TOKEN} {PROBE}")
            if self.issue == "conflict":
                self.games[-1]["title"] = "Replacement"
            selected = 77 if self.issue == "wrong_id" else KEY
            return dict(games=copy.deepcopy(self.games), selected=selected)
        assert body["key"] == KEY
        if path == "/api/library/remove":
            assert not self.live and self.routing["game"] != self.games[-1]
            self.games.pop()
            if self.issue == "lost_remove":
                raise OSError(TOKEN)
            return {"games": copy.deepcopy(self.games)}
        assert path == "/api/routing" and set(body) == {"key", "style", "route"}
        route = body["route"]
        self.games[-1].update(rule=route, style=body["style"])
        if route == "native" or self.separate:
            assert not self.live and self.routing["game"] is None
            if self.issue == "lost_ready":
                self.broker["ready"] = False
        else:
            assert self.live and self.routing["game"]["id"] == KEY
            if route == "forza" and self.issue == "interrupt":
                raise KeyboardInterrupt
            self.update(route, body["style"])
            if route == "generic" and self.issue == "no_xbox":
                self.device["xinput"] = False
            if route == "generic" and self.issue == "preference":
                self.s["trigger_strength"] = 0.42
        return self.status()

    @contextmanager
    def probe(self):
        self.files += 1
        try:
            yield PROBE
        finally:
            self.files -= 1

    def popen(self, cmd, **kwargs):
        assert cmd == [str(PROBE)] and not self.live and self.files == 1
        assert not self.exit_at and kwargs["creationflags"] == 0x08000000
        assert kwargs["stdin"] == subprocess.PIPE
        self.starts += 1
        self.live = True
        rule = self.games[-1]["rule"]
        self.update("generic" if rule == "auto" else rule)
        if self.issue == "fell_back":
            self.update("generic")
            self.routing.update(requested="native", error=TOKEN)

        def stop():
            self.stops += 1
            self.live = False
            if self.issue != "other":
                self.exit_at = self.clock + 2.2

        def wait(timeout):
            if self.issue == "hang" and not self.killed:
                raise subprocess.TimeoutExpired(cmd, timeout)
            return 0

        return SimpleNamespace(
            stdin=SimpleNamespace(close=stop),
            wait=wait,
            poll=lambda: None,
            kill=lambda: setattr(self, "killed", self.killed + 1),
        )

    def sleep(self, duration):
        self.clock += duration

    def clean(self):
        assert self.files == 0 and not self.live and self.starts == self.stops
        assert self.games == [OTHER]
        permitted = ("/api/library/add", "/api/library/remove", "/api/routing")
        assert all(p in permitted for p, _ in self.posts)
        assert all(body.get("key", KEY) == KEY for _, body in self.posts)

    def routes(self):
        return [body["route"] for path, body in self.posts if path == "/api/routing"]


@pytest.fixture
def sim(monkeypatch):
    s = Simulator()
    monkeypatch.setattr(verify, "time", SimpleNamespace(monotonic=lambda: s.clock, sleep=s.sleep))
    monkeypatch.setattr(verify, "ordinary_user", lambda: s.ordinary)
    monkeypatch.setattr(verify, "listener_pid", lambda: s.pid)
    monkeypatch.setattr(verify, "other_steam_game", lambda: s.steam)
    monkeypatch.setattr(verify, "request", s.request)
    monkeypatch.setattr(verify, "probe_copy", s.probe)
    monkeypatch.setattr(verify, "probe_bytes", lambda path: path == PROBE or pytest.fail("wrong file"))
    monkeypatch.setattr(
        verify,
        "subprocess",
        SimpleNamespace(
            Popen=s.popen,
            PIPE=subprocess.PIPE,
            DEVNULL=subprocess.DEVNULL,
            TimeoutExpired=subprocess.TimeoutExpired,
            CREATE_NO_WINDOW=0x08000000,
        ),
    )
    return s


def private(report):
    text = json.dumps(report)
    for value in (SESSION, TOKEN, str(PID), str(KEY), PROBE.stem, "private", OTHER["title"]):
        assert value not in text


@pytest.mark.parametrize(
    "capable,ready,expected",
    [
        (True, True, "skipped"),
        (False, True, "skipped"),
        (True, False, "skipped"),
        (None, False, "skipped"),
        (False, False, "planner"),
    ],
)
def test_default_never_arms_native(sim, capable, ready, expected):
    sim.native["can_bridge"] = capable
    sim.broker["ready"] = ready
    report = verify.verify()
    assert report["passed"] and report["fallback"] == expected
    assert sim.routes() == ["generic", "forza", "plugin", "steam", "generic"]
    assert sim.starts == 1
    sim.clean()
    private(report)


def test_default_old_status_no_capability_is_not_permission_to_try(sim):
    del sim.native["can_bridge"], sim.native["broker"]
    sim.s["trigger_strength"] = 0
    report = verify.verify()
    assert report["passed"] and report["fallback"] == "skipped"
    assert "native" not in sim.routes()
    sim.clean()


@pytest.mark.parametrize("via_service", [True, False])
def test_independent_starts_do_not_change_a_running_rule(sim, monkeypatch, via_service):
    sim.separate = True
    created = []

    @contextmanager
    def distinct():
        program = PROBE.parent / f"DS4AnyGame.RouteProbe-{len(created)}.exe"
        key = 10_000_000_000 + zlib.crc32(str(program).casefold().encode())
        created.append(key)
        monkeypatch.setitem(globals(), "PROBE", program)
        monkeypatch.setitem(globals(), "KEY", key)
        with sim.probe() as entry:
            yield entry

    monkeypatch.setattr(verify, "probe_copy", distinct)
    report = verify.verify(via_service, separate=True)
    expected = ["native", "forza", "generic"] * 2 if via_service else ["forza", "plugin", "generic"]
    assert report["passed"] and report["restored"] and report["same_client"]
    assert report["removed"] and report["separate_games"]
    assert [row["route"] for row in report["rounds"]] == expected
    assert len(set(created)) == sim.starts == sim.stops == len(expected)
    assert sim.games == [OTHER] and not sim.live and not sim.files
    for row in report["rounds"]:
        assert row["bluetooth_restored"] and row["restore_ms"] >= 2000
        if row["route"] == "native":
            assert row["via_service"] and row["verified_usb"]
    private(report)


def test_different_probes_must_not_reuse_game_ids(sim):
    sim.separate = True
    report = verify.verify(native=True, separate=True)
    assert report["failure"] == "entry_conflict" and sim.starts == 1
    sim.clean()


def test_two_full_native_rounds_and_anonymous_metrics(sim):
    report = verify.verify(native=True)
    assert report["passed"] and report["removed"] and report["restored"] and report["same_client"]
    assert report["version"] == "0.3.0"
    assert sim.routes() == ["native", "forza", "generic"] * 2
    assert sim.starts == 2 and len(report["rounds"]) == 2
    for row in report["rounds"]:
        assert row["verified_usb"] and row["bluetooth_restored"] and row["via_service"]
        assert row["native_ms"] >= 400 and row["forza_ms"] >= 400 and row["restore_ms"] >= 2000
    sim.clean()
    private(report)


@pytest.mark.parametrize(
    "field,value",
    [
        ("native.admin", True),
        ("native.can_bridge", False),
        ("native.can_bridge", 1),
        ("native.state", "releasing"),
        ("native.installed", False),
        ("native.cleanup_pending", True),
        ("native.active", True),
        ("native.registered", True),
        ("native.broker.ready", False),
        ("native.broker.ready", 1),
        ("native.broker.busy", True),
        ("native.broker.pending", True),
        ("native.broker.cleanup", True),
        ("native.broker.installed", False),
        ("native.broker.controller_matches", False),
        ("native.broker.error", TOKEN),
        ("device.connected", False),
        ("device.transport", "USB"),
        ("device.xinput", True),
        ("device.input_hz", 0),
        ("device.input.l2", 120),
        ("device.input.b0", 40),
        ("device.input.lx", 0),
        ("device.input.touch", {"active": True}),
        ("routing.enabled", False),
        ("routing.manual", True),
        ("routing.game", OTHER),
        ("effect.source", "test"),
        ("profile", "racing"),
        ("enabled", False),
        ("mode", "xinput"),
        ("audio_enabled", True),
        ("sources.forza.active", True),
        ("cyberpunk.active", True),
        ("rumble.levels", [1, 0]),
    ],
)
def test_native_preflight_fails_without_any_mutation(sim, field, value):
    *keys, name = field.split(".")
    target = sim.s
    for key in keys:
        target = target[key]
    target[name] = value
    report = verify.verify(native=True)
    assert not report["passed"] and report["stage"] == "preflight"
    assert not sim.posts and sim.starts == 0
    sim.clean()
    private(report)


@pytest.mark.parametrize("blocked", ["steam", "elevated", "existing", "legacy"])
def test_no_collision_or_missing_broker(sim, blocked):
    if blocked == "steam":
        sim.steam = True
    if blocked == "elevated":
        sim.ordinary = False
    if blocked == "existing":
        sim.games.append(dict(OTHER, id=KEY))
    if blocked == "legacy":
        del sim.native["broker"]
    assert not verify.verify(native=True)["passed"]
    assert not sim.posts and not sim.starts and not sim.files


@pytest.mark.parametrize(
    "issue,stage",
    [
        ("unverified", "native"),
        ("legacy", "native"),
        ("fell_back", "native"),
        ("cleanup", "forza"),
        ("registered", "forza"),
        ("no_input", "forza"),
        ("wrong_profile", "forza"),
        ("no_xbox", "generic"),
        ("preference", "generic"),
        ("interrupt", "forza"),
        ("hang", "exit"),
        ("other", "native"),
        ("lost_add", "register"),
        ("wrong_id", "register"),
        ("lost_ready", "arm"),
    ],
)
def test_failure_stops_only_owned_probe_and_removes_only_our_entry(sim, issue, stage):
    sim.issue = issue
    report = verify.verify(native=True)
    assert not report["passed"] and report["stage"] == stage
    assert report["removed"]
    assert report["restored"] == (issue not in ("other", "preference"))
    assert sim.killed == int(issue == "hang")
    if stage in ("register", "arm"):
        assert not sim.starts
    if issue == "other":
        assert sim.routing["game"] == OTHER and sim.routes() == ["native"]
    if issue == "fell_back":
        assert report["failure"] == "native_fell_back" and sim.routes() == ["native"]
    if issue == "preference":
        assert sim.s["trigger_strength"] == 0.42  # Never overwrite a concurrent user change.
    sim.clean()
    private(report)


@pytest.mark.parametrize("issue", ["pid", "session", "elevated"])
def test_do_not_write_to_replaced_client(sim, issue):
    sim.issue = issue
    report = verify.verify(native=True)
    assert not report["passed"] and not report["same_client"] and not report["removed"]
    assert not sim.live and not sim.files
    assert [path for path, _ in sim.posts] == ["/api/library/add", "/api/routing"]
    private(report)


def test_replaced_library_row_never_removed_even_if_key_matches(sim):
    sim.issue = "conflict"
    report = verify.verify(native=True)
    assert report["failure"] == "entry_conflict"
    assert not sim.starts and not sim.files and sim.games[-1]["title"] == "Replacement"
    assert [p for p, _ in sim.posts] == ["/api/library/add"]


def test_second_round_must_recheck_stored_rule_before_starting_probe(sim, monkeypatch):
    def change_rule(path, body=None, token=None):
        result = sim.request(path, body, token)
        if path == "/api/routing" and body["route"] == "native" and sim.starts == 1:
            sim.games[-1]["rule"] = "generic"
        return result

    monkeypatch.setattr(verify, "request", change_rule)
    report = verify.verify(native=True)
    assert report["failure"] == "unexpected_rule" and report["restored"]
    assert sim.starts == 1
    sim.clean()


def test_existing_native_rule_on_new_row_cannot_be_run_in_default_mode(sim, monkeypatch):
    def stale_rule(path, body=None, token=None):
        result = sim.request(path, body, token)
        if path == "/api/library/add":
            sim.games[-1]["rule"] = "native"
        return result

    monkeypatch.setattr(verify, "request", stale_rule)
    result = verify.verify()
    assert result["failure"] == "unexpected_rule" and result["removed"]
    assert not sim.starts and not sim.routes()
    sim.clean()


def test_lost_remove_response_reconciles_without_double_delete(sim):
    sim.issue = "lost_remove"
    assert verify.verify(native=True)["passed"]
    assert [p for p, _ in sim.posts].count("/api/library/remove") == 1
    sim.clean()


def test_game_seen_on_next_watch_tick_prevents_registration(sim):
    original = sim.status

    def later():
        if sim.clock >= 0.8:
            sim.routing["game"] = OTHER
        return original()

    sim.status = later
    assert verify.verify(native=True)["failure"] == "other_game"
    assert not sim.posts
    sim.clean()


def test_spurious_version_text_is_not_logged(sim):
    sim.s["version"] = TOKEN
    sim.broker["version"] = TOKEN
    result = verify.verify(native=True)
    assert result["passed"]
    private(result)


def test_only_exclusive_disposable_probe_is_removed(monkeypatch, tmp_path):
    def fake_compile(path):
        assert not path.exists()
        path.write_bytes(b"fixture")

    monkeypatch.setattr(verify, "ROOT", tmp_path)
    monkeypatch.setattr(verify, "compile_probe", fake_compile)
    sibling = tmp_path / "keep"
    sibling.write_bytes(b"original")
    with pytest.raises(KeyboardInterrupt), verify.probe_copy() as path:
        assert verify.probe_bytes(path) == b"fixture"
        path.write_bytes(b"edited")
        with pytest.raises(verify.CheckFailed, match="unexpected_probe"):
            verify.probe_bytes(path)
        raise KeyboardInterrupt
    assert not path.exists() and not path.parent.exists()
    assert sibling.read_bytes() == b"original"
    assert not verify._DIGESTS


def test_loopback_never_redirects_or_sends_token_on_read(monkeypatch):
    factory = MagicMock()
    conn = factory.return_value
    response = conn.getresponse.return_value
    response.status = 307
    monkeypatch.setattr(verify.http.client, "HTTPConnection", factory)
    with pytest.raises(verify.CheckFailed, match="http_error"):
        verify.request("/api/routing", {"key": KEY, "style": "auto"}, TOKEN)
    factory.assert_called_once_with("127.0.0.1", 26760, timeout=50)
    conn.request.assert_called_once()
    assert conn.request.call_args.args[3]["X-DSAny-Token"] == TOKEN
    conn.close.assert_called_once()
    response.status = 200
    response.read.return_value = b"{}"
    assert verify.request("/api/status", token=TOKEN) == {}
    assert conn.request.call_args.args[3] == {}
    with pytest.raises(verify.CheckFailed, match="write_scope"):
        verify.request("/api/mode", {}, TOKEN)
    assert factory.call_count == 2


def test_windows_pid_read_retries_growing_table_without_querying_windows(monkeypatch):
    blob = struct.pack("<II4s2s10xI", 1, 2, b"\x7f\0\0\x01", b"\x68\x88", PID)
    calls = []

    def query(table, size, sort, family, kind, reserved):
        calls.append((family, kind))
        size = ctypes.cast(size, ctypes.POINTER(ctypes.c_uint32))
        if len(calls) <= 2:
            size[0] = 4 if table is None else len(blob)
            return 122
        ctypes.memmove(table, blob, len(blob))
        return 0

    api = SimpleNamespace(iphlpapi=SimpleNamespace(GetExtendedTcpTable=query))
    monkeypatch.setattr(verify.ctypes, "windll", api, raising=False)
    assert verify.listener_pid() == PID
    assert calls == [(2, 3)] * 3


def test_windows_listener_requires_unique_local_pid():
    def row(pid, port=26760, state=2, ip=b"\x7f\0\0\x01"):
        return struct.pack("<I4s2s10xI", state, ip, port.to_bytes(2, "big"), pid)

    values = [row(11, 8080), row(22, state=5), row(33, ip=bytes(4)), row(PID)]
    assert verify._listener(struct.pack("<I", 4) + b"".join(values)) == PID
    for bad in (bytes(4), struct.pack("<I", 2) + row(PID) + row(44), struct.pack("<I", 2) + row(44)):
        with pytest.raises(verify.CheckFailed):
            verify._listener(bad)


def test_does_not_abbreviate_native(sim):
    with pytest.raises(SystemExit):
        verify.main(["--nat"])
    assert sim.posts == []


@pytest.mark.parametrize(
    "args,filename",
    [
        ([], "route-smoke.json"),
        (["--native"], "route-native-smoke.json"),
    ],
)
def test_cli_outputs_only_sanitized_json_in_memory(sim, args, filename, monkeypatch, capsys):
    files = {}

    class Sink:
        def __truediv__(self, name):
            self.name = name
            return self

        def mkdir(self, exist_ok):
            assert exist_ok and self.name == "runtime"

        def write_text(self, text, encoding):
            files[self.name] = text

    monkeypatch.setattr(verify, "ROOT", Sink())
    sim.issue = "lost_add"
    assert verify.main(args) == 1
    payload = capsys.readouterr().out
    assert files == {filename: payload}
    report = json.loads(payload)
    assert not report["passed"] and report["removed"]
    private(report)
    sim.clean()
