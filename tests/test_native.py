"""No real child processes, PnP queries, controller handles or elevation."""

import json
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from dsany import native, native_usb

PAD = "aa:bb:cc:dd:ee:ff"
OTHER = "11:22:33:44:55:66"
URL = "usbip://127.0.0.1:3240/1-3"
IMPORTS = f"Port 07: device in use at high-speed\n           -> {URL}\n"


class Engine:
    def __init__(self):
        self.lock = threading.RLock()
        self.enabled = self.audio_enabled = True
        self.mode = "xinput"
        self.logs = []
        self.log = self.logs.append
        self.resets = 0
        self.device = SimpleNamespace(
            address="AABBCCDDEEFF",
            pid=0x0CE6,
            bt=True,
            released=threading.Event(),
            status={"connected": True, "transport": "Bluetooth"},
        )
        self.device.released.set()

    def device_released(self):
        with self.lock:
            self.resets += 1

    def emergency_stop(self, persist=False):
        with self.lock:
            self.enabled = self.audio_enabled = False


class Service:
    def __init__(self):
        self.engine = Engine()
        self.target = dict(address=PAD, online=True, registered=False, name="Wireless Controller")
        self.targets = [dict(self.target, address=OTHER), self.target]
        self.entries = {
            OTHER: dict(
                address=OTHER,
                connected=True,
                profile="ds5",
                ports=[],
                path="usbip://127.0.0.1:3240/1-1",
            )
        }
        self.calls = []
        self.overrides = {}
        self.hids = {"other"}
        self.show_usb = self.connected = True
        self.imports = IMPORTS
        self.auto_remove = True

    def commands(self, command):
        return [call for call in self.calls if call[0] == command]

    def reply(self, command, *args):
        if command == "list-targets":
            return self.targets
        if command == "list":
            return list(self.entries.values())
        if command == "attach":
            assert self.engine.mode == "native" and self.engine.device.released.is_set()
            assert args[0] == PAD and PAD not in self.entries
            config = dict(address=PAD, profile=args[2], ports=[])
            self.entries[PAD] = dict(config, connected=self.connected, path=URL)
            if self.show_usb:
                self.hids.add("new")
            return [dict(config, OK=True, error="")]
        if command == "port":
            return self.imports
        assert command == "detach" and args == (PAD,)
        del self.entries[PAD]
        if self.auto_remove:
            self.hids.discard("new")
        return [dict(address=PAD, OK=True, error="")]

    def run(self, argv, **kwargs):
        executable, command, *args = argv
        expected = "usbip.exe" if command == "port" else "vdsctl.exe"
        assert Path(executable).name == expected
        assert kwargs["timeout"] > 0 and kwargs["creationflags"] == 0x08000000
        self.calls.append((command, *args))
        response = self.overrides.get(command, self.reply)(command, *args)
        if isinstance(response, subprocess.CompletedProcess):
            return response
        if not isinstance(response, str):
            response = "".join(json.dumps(row) + "\n" for row in response)
        return subprocess.CompletedProcess(argv, 0, response, "")


@pytest.fixture
def sim(monkeypatch):
    service = Service()
    shell = SimpleNamespace(IsUserAnAdmin=lambda: True)
    monkeypatch.setattr(native, "ctypes", SimpleNamespace(windll=SimpleNamespace(shell32=shell)))
    monkeypatch.setattr(
        native, "subprocess", SimpleNamespace(run=service.run, TimeoutExpired=subprocess.TimeoutExpired)
    )
    bridge = service.bridge = native.NativeBridge(service.engine, Path("fake"))
    bridge.directory = Path("fake") / "vDS"
    original = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda p: p == bridge.ctl or original(p))
    monkeypatch.setattr(native_usb, "hid_instances", lambda pid: set(service.hids))
    monkeypatch.setattr(
        native_usb,
        "_on_virtual_port",
        lambda device, pid, port: device == "new" and pid == service.engine.device.pid and port == 7,
    )
    bridge.MONITOR = 60
    bridge.POLL = 0.003
    bridge.READY_TIMEOUT = bridge.RECOVER_TIMEOUT = 0.09
    bridge.RELEASE_TIMEOUT = bridge.REMOVE_TIMEOUT = 0.02
    yield service
    service.overrides.clear()
    service.hids.clear()
    bridge.stop()
    assert OTHER in service.entries
    assert all(call == ("detach", PAD) for call in service.commands("detach"))


def wait_until(condition, timeout=2):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out waiting for bridge"
        time.sleep(0.002)


@pytest.mark.parametrize("pid,profile", [(0x0CE6, "ds5"), (0x0DF2, "dse")])
def test_same_pad_auto_port_and_idempotent_stop(sim, pid, profile):
    sim.engine.device.pid = pid
    sim.target.update(address=PAD.upper(), name="用户改过的名称")
    b = sim.bridge
    b.start()
    b.start()
    assert sim.commands("attach") == [("attach", PAD, "--profile", profile)]
    assert sim.engine.mode == "native" and sim.engine.enabled and not sim.engine.audio_enabled
    assert b.status()["active"] and b.status()["registered"] and b.status()["profile"] == profile
    assert b.status()["state"] == "active"
    calls = sim.calls.copy()
    for _ in range(50):
        json.dumps(b.status())
    assert sim.calls == calls
    thread = b._session.monitor
    b.stop()
    b.stop()
    assert not thread.is_alive()
    assert not b.status()["active"] and not b.status()["registered"]
    assert sim.engine.mode == "xinput" and sim.engine.enabled and sim.engine.audio_enabled
    assert sim.engine.resets == 2
    assert sim.commands("detach") == [("detach", PAD)]


def test_admin_required_no_elevation_or_device_change(sim):
    sim.bridge.admin = False
    assert sim.bridge.status()["needs_admin"]
    with pytest.raises(ValueError, match="管理员"):
        sim.bridge.start()
    assert not sim.calls and sim.engine.resets == 0
    assert "管理员" in sim.bridge.status()["error"]


@pytest.mark.parametrize(
    "issue",
    [
        "disabled",
        "usb",
        "stale",
        "address",
        "unknown_pid",
        "other_only",
        "offline",
        "ambiguous",
        "profile",
        "invalid_json",
    ],
)
def test_cannot_use_first_online_or_unverified_target(sim, issue):
    if issue == "disabled":
        sim.engine.emergency_stop()
    elif issue == "usb":
        sim.engine.device.status["transport"] = "USB"
    elif issue == "stale":
        sim.engine.device.status["connected"] = False
    elif issue == "address":
        sim.engine.device.address = "xxAABBCCDDEEFF"
    elif issue == "unknown_pid":
        sim.engine.device.pid = 0x05C4
    elif issue == "other_only":
        sim.targets.pop()
    elif issue == "offline":
        sim.target["online"] = False
    elif issue == "ambiguous":
        sim.targets.append(sim.target.copy())
    elif issue == "profile":
        sim.target["profile"] = "dse"
    elif issue == "invalid_json":
        sim.overrides["list-targets"] = lambda *_: "oops\n"
    with pytest.raises(ValueError):
        sim.bridge.start()
    assert sim.engine.enabled == (issue != "disabled")
    assert sim.engine.mode == "xinput" and not sim.engine.resets
    assert not sim.commands("attach") and not sim.commands("detach")


@pytest.mark.parametrize("where", ["list-targets", "list", "race", "release"])
def test_existing_registration_never_adopted_or_detached(sim, where):
    config = dict(address=PAD, profile="ds5", ports=[])
    if where == "list-targets":
        sim.target["registered"] = True
    elif where == "list":
        sim.entries[PAD] = dict(config, connected=False, path="")
    elif where == "race":

        def already_registered(*_):
            sim.entries[PAD] = dict(config, connected=True, path=URL)
            return [dict(config, OK=False, error="address is already registered")]

        sim.overrides["attach"] = already_registered
    elif where == "release":
        sim.overrides["list-targets"] = lambda *_: [
            dict(sim.target, registered=sim.engine.mode == "native")
        ]
    with pytest.raises(ValueError, match="已在 vDS 登记"):
        sim.bridge.start()
    sim.bridge.stop()
    assert not sim.bridge.status()["registered"] and not sim.commands("detach")
    assert bool(sim.commands("attach")) == (where == "race")
    assert sim.engine.audio_enabled and sim.engine.mode == "xinput"


@pytest.mark.parametrize(
    "reply",
    [
        "",
        "not JSON",
        "null",
        "{}",
        '{"OK":true}',
        '{"OK":"true"}',
        '{"OK":false,"error":"rejected"}',
        [{"address": OTHER, "OK": True, "ports": [], "profile": "ds5"}],
        [{"address": PAD, "OK": True, "ports": [0], "profile": "ds5"}],
        [{"address": PAD, "OK": True, "ports": [], "profile": "dse"}],
    ],
)
def test_missing_or_mismatched_ack_is_never_ownership(sim, reply):
    sim.overrides["attach"] = lambda *_: reply
    with pytest.raises(ValueError):
        sim.bridge.start()
    assert not sim.commands("detach") and not sim.bridge.status()["registered"]
    assert sim.engine.mode == "xinput" and sim.engine.audio_enabled


def test_attach_timeout_may_have_written_database_no_blind_detach(sim):
    def timeout(*args):
        sim.reply(*args)
        raise subprocess.TimeoutExpired("vdsctl.exe", 4)

    sim.overrides["attach"] = timeout
    with pytest.raises(ValueError, match="超时"):
        sim.bridge.start()
    assert PAD in sim.entries and not sim.commands("detach")
    assert not sim.bridge.status()["registered"]


def test_release_event_must_complete_before_attach(sim):
    sim.engine.device.released.clear()
    with pytest.raises(ValueError, match="释放物理手柄超时"):
        sim.bridge.start()
    assert not sim.commands("attach") and not sim.commands("detach")
    assert sim.engine.mode == "xinput" and sim.engine.audio_enabled


@pytest.mark.parametrize("failure", ["worker", "hid", "preexisting", "wrong_port", "wrong_url"])
def test_both_checks_required_or_timeout_and_rollback(sim, failure):
    if failure == "worker":
        sim.connected = False
    elif failure == "hid":
        sim.show_usb = False
    elif failure == "preexisting":
        sim.hids.add("new")
    elif failure == "wrong_port":
        sim.imports = IMPORTS.replace("07", "03")
    else:
        sim.imports = IMPORTS.replace("1-3", "1-30")
    with pytest.raises(ValueError, match="验证超时"):
        sim.bridge.start()
    assert not sim.bridge.status()["registered"] and not sim.bridge.status()["active"]
    assert sim.bridge.status()["state"] == "error"
    assert sim.commands("detach") == [("detach", PAD)]
    assert sim.engine.mode == "xinput" and sim.engine.audio_enabled
    assert not any("已接管" in message for message in sim.engine.logs)


def test_physical_device_changes_during_lookup(sim):
    def swap_pad(*args):
        sim.engine.device.address = "112233445566"
        return sim.reply(*args)

    sim.overrides["list"] = swap_pad
    with pytest.raises(ValueError, match="手柄已变化"):
        sim.bridge.start()
    assert sim.engine.resets == 0 and not sim.commands("attach")


def test_service_error_and_permission_messages(sim):
    def denied(*_):
        return subprocess.CompletedProcess([], 1, "", "failed to connect: Access is denied.")

    sim.overrides["list-targets"] = denied
    with pytest.raises(ValueError, match="管理员"):
        sim.bridge.start()
    sim.overrides["list-targets"] = lambda *_: subprocess.CompletedProcess(
        [], 1, "", "vdsctl: failed to connect pipe"
    )
    with pytest.raises(ValueError, match="vdsd"):
        sim.bridge.start()
    assert sim.engine.resets == 0


def test_status_does_not_wait_for_inflight_verification(sim):
    entered, proceed = threading.Event(), threading.Event()
    b = sim.bridge
    b.READY_TIMEOUT = 3

    def stall(*args):
        entered.set()
        assert proceed.wait(2)
        return sim.reply(*args)

    sim.overrides["port"] = stall
    worker = threading.Thread(target=b.start)
    worker.start()
    try:
        assert entered.wait(1)
        start = time.monotonic()
        calls = list(sim.calls)
        for _ in range(100):
            status = b.status()
            assert status["registered"] and not status["active"]
            assert status["state"] == "verifying" and not sim.engine.logs
        assert time.monotonic() - start < 0.5
        assert sim.calls == calls
    finally:
        proceed.set()
        worker.join(3)
    assert b.status()["active"]


@pytest.mark.parametrize("kind", ["list", "usb", "exception"])
def test_async_loss_and_recovery_without_reattach_or_polling_status(sim, kind):
    b = sim.bridge
    b.MONITOR, b.RECOVER_TIMEOUT = 0.01, 1
    b.start()
    if kind == "list":
        sim.entries[PAD]["connected"] = False
    elif kind == "usb":
        sim.hids.remove("new")
    else:
        sim.overrides["list"] = lambda *_: "broken"
    wait_until(lambda: b.status()["state"] == "reconnecting")
    assert not b.status()["active"] and b.status()["registered"]
    sim.entries[PAD]["connected"] = True
    sim.hids.add("new")
    sim.overrides.clear()
    wait_until(lambda: b.status()["active"])
    assert not b.status()["error"] and not sim.commands("detach")
    assert len(sim.commands("attach")) == 1


@pytest.mark.parametrize("kind", ["list", "usb", "disabled"])
def test_monitor_rolls_back_persistent_loss_even_without_status_requests(sim, kind):
    b = sim.bridge
    b.MONITOR = 0.01
    b.start()
    thread = b._session.monitor
    if kind == "list":
        sim.entries[PAD]["connected"] = False
    elif kind == "usb":
        sim.hids.remove("new")
    else:
        sim.engine.emergency_stop(persist=True)
        assert not b.status()["active"]
    thread.join(2)
    assert not thread.is_alive() and sim.commands("detach") == [("detach", PAD)]
    assert not b.status()["active"] and not b.status()["registered"]
    assert sim.engine.mode == "xinput" and sim.engine.enabled == (kind != "disabled")
    assert sim.engine.audio_enabled == (kind != "disabled")
    b.stop()
    assert len(sim.commands("detach")) == 1


@pytest.mark.parametrize("change", ["removed", "profile", "ports"])
def test_replacement_ends_ownership_permanently(sim, change):
    b = sim.bridge
    b.MONITOR = 0.01
    b.start()
    thread = b._session.monitor
    sim.hids.remove("new")
    if change == "removed":
        del sim.entries[PAD]
    elif change == "profile":
        sim.entries[PAD]["profile"] = "dse"
    else:
        sim.entries[PAD]["ports"] = [0]
    thread.join(2)
    assert not thread.is_alive() and not b.status()["registered"]
    sim.entries[PAD] = dict(address=PAD, profile="ds5", ports=[], connected=True, path=URL)
    b.stop()
    assert not sim.commands("detach") and PAD in sim.entries
    assert sim.engine.mode == "xinput"


def test_external_replacement_between_last_probe_and_stop(sim):
    sim.bridge.start()
    sim.entries[PAD]["ports"] = [2]
    sim.hids.discard("new")
    sim.bridge.stop()
    assert not sim.commands("detach") and not sim.bridge.status()["registered"]


def test_partial_list_reply_blocks_detach_until_identity_can_be_checked(sim):
    sim.bridge.start()
    sim.overrides["list"] = lambda *_: [{"address": PAD, "connected": True}]
    with pytest.raises(RuntimeError, match="无法核对手柄归属"):
        sim.bridge.stop()
    assert not sim.commands("detach") and sim.bridge.status()["cleanup_pending"]
    sim.overrides.clear()
    sim.bridge.stop()
    assert sim.commands("detach") == [("detach", PAD)]


@pytest.mark.parametrize("failure", ["list", "detach", "slow_removal"])
def test_cleanup_failure_can_retry_without_recapturing_endpoint(sim, failure):
    b = sim.bridge
    b.start()
    if failure == "slow_removal":
        sim.auto_remove = False
    else:
        sim.overrides[failure] = lambda *_: [{"OK": False, "error": "service busy"}]
    with pytest.raises(RuntimeError, match="清理未完成"):
        b.stop()
    assert not b.status()["active"] and b.status()["cleanup_pending"]
    assert b.status()["registered"] == (failure != "slow_removal")
    assert sim.engine.mode == "native" and not sim.engine.audio_enabled
    if failure == "list":
        assert not sim.commands("detach")
    with pytest.raises(ValueError, match="先停止"):
        b.start()
    sim.overrides.clear()
    sim.hids.discard("new")
    b.stop()
    assert not b.status()["cleanup_pending"] and not b.status()["registered"]
    assert sim.engine.mode == "xinput" and sim.engine.audio_enabled
    assert len(sim.commands("detach")) == (2 if failure == "detach" else 1)


def test_failed_verification_and_detach_keep_retryable_ownership(sim):
    sim.show_usb = False
    sim.overrides["detach"] = lambda *_: [{"OK": False, "error": "service busy"}]
    with pytest.raises(ValueError, match="验证超时.*清理未完成"):
        sim.bridge.start()
    assert sim.bridge.status()["cleanup_pending"] and sim.bridge.status()["registered"]
    sim.engine.emergency_stop()
    sim.overrides.clear()
    sim.bridge.stop()
    assert not sim.engine.audio_enabled and not sim.engine.enabled
    assert sim.engine.mode == "xinput"


def test_emergency_stop_during_attach_cannot_reenable_feedback(sim):
    def emergency(*args):
        response = sim.reply(*args)
        sim.engine.emergency_stop(persist=True)
        return response

    sim.overrides["attach"] = emergency
    with pytest.raises(ValueError, match="暂停"):
        sim.bridge.start()
    assert sim.commands("detach") == [("detach", PAD)]
    assert sim.engine.mode == "xinput" and not sim.engine.audio_enabled and not sim.engine.enabled


def test_stop_cancels_waiting_start_and_resets_before_return(sim):
    b = sim.bridge
    b.READY_TIMEOUT, b.POLL = 30, 10
    sim.connected = False
    errors = []

    def start():
        try:
            b.start()
        except ValueError as exc:
            errors.append(str(exc))

    worker = threading.Thread(target=start)
    worker.start()
    wait_until(lambda: b.status()["error"])
    started = time.monotonic()
    b.stop()
    worker.join(1)
    assert time.monotonic() - started < 1
    assert len(errors) == 1 and "取消" in errors[0]
    assert sim.commands("detach") == [("detach", PAD)]
    assert not b.status()["registered"] and sim.engine.mode == "xinput"


def test_concurrent_stop_during_reconnect_joins_monitor_once(sim):
    b = sim.bridge
    b.MONITOR, b.RECOVER_TIMEOUT = 0.01, 30
    b.start()
    monitor = b._session.monitor
    sim.entries[PAD]["connected"] = False
    wait_until(lambda: b.status()["state"] == "reconnecting")
    workers = [threading.Thread(target=b.stop) for _ in range(4)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(1)
        assert not worker.is_alive()
    assert not monitor.is_alive() and sim.commands("detach") == [("detach", PAD)]
    assert b.status()["state"] == "idle" and sim.engine.mode == "xinput"


def test_not_registered_detach_ack_cannot_target_a_subsequent_replacement(sim):
    sim.bridge.start()

    def gone(*_):
        sim.hids.discard("new")
        # An external client has already removed and recreated the same config.
        sim.entries[PAD] = dict(sim.entries[PAD])
        return [{"OK": False, "error": "address is not registered", "address": ""}]

    sim.overrides["detach"] = gone
    sim.bridge.stop()
    sim.overrides.clear()
    sim.bridge.stop()
    assert not sim.bridge.status()["registered"] and PAD in sim.entries
    assert sim.commands("detach") == [("detach", PAD)]


def test_stale_positive_snapshot_expires_without_io(sim):
    b = sim.bridge
    b.start()
    b._verified_at -= b.MONITOR + 5
    calls = list(sim.calls)
    assert not b.status()["active"] and b.status()["state"] == "reconnecting"
    assert sim.calls == calls


def test_verification_deadline_stops_further_probes_but_allows_cleanup(sim, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(native, "time", SimpleNamespace(monotonic=lambda: now[0]))
    timeouts = []

    def delayed_list(argv, **kwargs):
        timeouts.append((argv[1], kwargs["timeout"]))
        if argv[1] == "list" and sim.bridge.status()["state"] == "verifying":
            now[0] += sim.bridge.READY_TIMEOUT + 1
        return sim.run(argv, **kwargs)

    monkeypatch.setattr(native.subprocess, "run", delayed_list)
    with pytest.raises(ValueError, match="验证超时"):
        sim.bridge.start()
    assert not sim.commands("port")
    assert timeouts[-3:] == [
        ("list", pytest.approx(sim.bridge.READY_TIMEOUT)),
        ("list", 4),
        ("detach", 4),
    ]
    assert sim.engine.mode == "xinput" and not sim.bridge.status()["registered"]


def test_waits_for_hid_even_after_service_connected(sim):
    sim.show_usb = False

    def delayed(*args):
        if len(sim.commands("port")) >= 2:
            sim.hids.add("new")
        else:
            assert not sim.bridge.status()["active"]
            assert not sim.engine.logs
        return sim.reply(*args)

    sim.overrides["port"] = delayed
    sim.bridge.start()
    assert sim.bridge.status()["active"] and len(sim.commands("port")) == 2


def test_change_while_releasing_blocks_attach(sim):
    def replace(*args):
        if sim.engine.mode == "native":
            sim.engine.device.pid = 0x0DF2
        return sim.reply(*args)

    sim.overrides["list-targets"] = replace
    with pytest.raises(ValueError, match="释放期间"):
        sim.bridge.start()
    assert not sim.commands("attach") and sim.engine.mode == "xinput"


def test_release_signal_with_open_handle_is_not_a_handoff(sim):
    sim.engine.device.handle = object()
    with pytest.raises(ValueError, match="尚未释放"):
        sim.bridge.start()
    assert not sim.commands("attach") and sim.engine.audio_enabled


def test_stop_during_preflight_never_releases_or_registers(sim):
    entered, proceed = threading.Event(), threading.Event()
    errors = []

    def pause(*args):
        entered.set()
        assert proceed.wait(2)
        return sim.reply(*args)

    def start():
        try:
            sim.bridge.start()
        except ValueError as exc:
            errors.append(str(exc))

    sim.overrides["list-targets"] = pause
    worker = threading.Thread(target=start)
    worker.start()
    assert entered.wait(1)
    stopper = threading.Thread(target=sim.bridge.stop)
    stopper.start()
    try:
        assert sim.bridge._session.cancel.wait(1)
    finally:
        proceed.set()
        worker.join(2)
        stopper.join(2)
    assert errors and not sim.engine.resets and not sim.commands("attach")
    assert sim.bridge.status()["state"] == "idle"


def test_local_api_uses_bridge_contract_and_cleans_up_at_exit(sim, monkeypatch, tmp_path):
    # In-process ASGI only. Don't scan the game library, bind ports or start HID.
    import asyncio

    import httpx

    from dsany import server

    isolated = server.Library(tmp_path, root=tmp_path, scanner=lambda: [], capabilities={})
    monkeypatch.setattr(server, "Library", lambda *_: isolated)
    app = server.create_app(tmp_path, tmp_path / "runtime", hardware=False)
    bridge = app.state.bridge
    bridge.directory = sim.bridge.directory
    bridge.MONITOR = 60
    bridge.READY_TIMEOUT = bridge.REMOVE_TIMEOUT = 0.1
    sim.engine = app.state.engine
    device = sim.engine.device
    device.address, device.pid, device.bt = "AABBCCDDEEFF", 0x0CE6, True
    device.status.update(connected=True, transport="Bluetooth")
    headers = {"X-DSAny-Token": app.state.token}

    async def exercise():
        transport = httpx.ASGITransport(app=app)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=transport, base_url="http://testserver", headers=headers
            ) as client,
        ):
            bridge.admin = False
            result = await client.post("/api/mode", json={"mode": "native"})
            assert result.status_code == 409 and "管理员" in result.json()["detail"]
            assert not sim.calls
            bridge.admin = True
            result = await client.post("/api/mode", json={"mode": "native"})
            assert result.status_code == 200 and result.json()["native"]["active"]
            calls = sim.calls.copy()
            assert (await client.get("/api/status")).json()["native"]["active"]
            assert sim.calls == calls
            result = (await client.post("/api/settings", json={"enabled": False})).json()
            assert not result["enabled"] and not result["native"]["registered"]
            assert not sim.engine.audio_enabled and len(sim.commands("detach")) == 1
            (await client.post("/api/settings", json={"enabled": True})).raise_for_status()
            result = await client.post("/api/mode", json={"mode": "native"})
            assert result.json()["native"]["active"]

    asyncio.run(exercise())
    assert len(sim.commands("detach")) == 2 and not bridge.status()["registered"]
    assert PAD not in sim.entries and OTHER in sim.entries


class ManagedChannel:
    """Exercise the same NativeBridge handoff with a non-elevated client."""

    def __init__(self, sim):
        self.sim = sim
        self.managed = False
        self.requests = []
        self.identity = PAD
        self.pid = 62

    def status(self, name=None):
        return self.pid if not name else 100

    def call(self, op, pid, timeout):
        assert pid == self.pid and timeout > 0
        self.requests.append(op)
        if op == "S":
            result = dict(
                protocol=1,
                address=self.identity,
                profile="ds5",
                version="0.3.0",
                busy=False,
                cleanup=False,
                owned=self.managed,
            )
        elif op == "T":
            result = dict(address=PAD, profile="ds5", online=True, registered=PAD in self.sim.entries)
        elif op == "L":
            if PAD not in self.sim.entries:
                result = {"empty": True}
            else:
                result = dict(self.sim.entries[PAD], managed=self.managed)
        elif op == "A":
            result = self.sim.reply("attach", PAD, "--profile", "ds5")[0]
            self.managed = True
        else:
            assert op == "D" and self.managed
            result = dict(self.sim.reply("detach", PAD)[0], profile="ds5")
            self.managed = False
        return json.dumps({**result, "OK": True}).encode()


@pytest.fixture
def ordinary(sim):
    from dsany.broker import Broker

    sim.channel = ManagedChannel(sim)
    sim.bridge.broker = Broker(sim.channel)
    sim.bridge.broker.refresh()
    sim.bridge.admin = False
    return sim


def test_ordinary_session_never_calls_vdsctl_or_elevation(ordinary):
    sim = ordinary
    for _ in range(4):
        state = sim.bridge.status()
        assert state["can_bridge"] and not state["admin"] and not state["needs_admin"]
        assert state["broker"]["controller_matches"]
        sim.bridge.start()
        assert sim.bridge.status()["via_service"] and sim.bridge.status()["active"]
        assert sim.engine.mode == "native" and sim.channel.managed
        sim.bridge.stop()
        assert sim.engine.mode == "xinput" and not sim.channel.managed
    assert sim.channel.requests.count("A") == sim.channel.requests.count("D") == 4
    assert sim.calls == [("port",)] * 4


def test_ordinary_client_cannot_adopt_wrong_device(ordinary):
    sim = ordinary
    sim.channel.identity = OTHER
    sim.bridge.broker.refresh()
    assert sim.bridge.status()["broker"]["state"] == "mismatch"
    with pytest.raises(ValueError, match="不符"):
        sim.bridge.start()
    assert not sim.calls and not sim.engine.resets
    assert set(sim.channel.requests) == {"S"}


def test_elevated_console_still_respects_the_service_binding(ordinary):
    ordinary.bridge.admin = True
    ordinary.channel.identity = OTHER
    ordinary.bridge.broker.refresh()
    assert not ordinary.bridge.status()["can_bridge"]
    with pytest.raises(ValueError, match="不符"):
        ordinary.bridge.start()
    assert not ordinary.calls and not ordinary.engine.resets


def test_ordinary_client_never_claims_an_existing_registration(ordinary):
    ordinary.entries[PAD] = dict(address=PAD, profile="ds5", ports=[], path=URL, connected=True)
    with pytest.raises(ValueError, match="已在 vDS"):
        ordinary.bridge.start()
    assert not ordinary.calls and not ordinary.engine.resets
    assert "D" not in ordinary.channel.requests and "A" not in ordinary.channel.requests


def test_ordinary_client_releases_after_failed_usb_verification(ordinary):
    sim = ordinary
    sim.show_usb = False
    with pytest.raises(ValueError, match="超时"):
        sim.bridge.start()
    assert sim.engine.mode == "xinput"
    assert sim.channel.requests.count("A") == sim.channel.requests.count("D") == 1


def test_ordinary_client_does_not_release_foreign_registration(ordinary):
    ordinary.bridge.start()
    ordinary.channel.managed = False
    ordinary.hids.discard("new")
    ordinary.bridge.stop()
    assert PAD in ordinary.entries
    assert "D" not in ordinary.channel.requests
