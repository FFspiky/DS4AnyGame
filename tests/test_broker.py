import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dsany import broker, server

PAD = broker.Binding("02:00:00:00:00:01", "ds5")
OTHER = broker.Binding("02:00:00:00:00:02", "ds5")


class Channel:
    def __init__(self):
        self.pid = 45
        self.requests = []
        self.setup_calls = []
        self.setup_result = 0
        self.report = dict(
            OK=True,
            protocol=1,
            address=PAD.address,
            profile=PAD.profile,
            version="0.3.0",
            owned=False,
            cleanup=False,
            busy=False,
            review=False,
        )

    def status(self, name=None):
        return self.pid if not name else 88

    def call(self, op, pid, timeout):
        self.requests.append((pid, op))
        assert pid == self.pid and timeout > 0
        assert op == "S"
        return json.dumps(self.report).encode()

    def setup(self, path, digest, args):
        self.setup_calls.append(args)
        if self.setup_result == 0:
            self.pid = None if args == ["remove"] else 45
        return self.setup_result


def system():
    channel = Channel()
    b = broker.Broker(channel)
    b.setup_ready = True
    return b, channel


def test_status_cache_and_exact_binding():
    b, c = system()
    assert not b.view()["ready"] and c.requests == []
    assert b.refresh().state == "ready"
    for _ in range(50):
        assert b.view(PAD)["ready"]
        assert not b.view(OTHER)["ready"]
        assert b.view(OTHER)["state"] == "mismatch"
        assert PAD.address not in json.dumps(b.view(PAD))
    assert c.requests == [(45, "S")]
    with pytest.raises(ValueError, match="不符"):
        b.begin(OTHER)
    c.pid = 0
    assert b.refresh().state == "stopped"
    c.pid = None
    assert b.refresh().state == "uninstalled"
    assert not c.setup_calls


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"cleanup": True}, "cleanup"),
        ({"cleanup": True, "review": True}, "review"),
        ({"busy": True}, "busy"),
        ({"protocol": True}, "incompatible"),
        ({"protocol": 2}, "incompatible"),
        ({"version": "bad"}, "incompatible"),
        ({"owned": 0}, "incompatible"),
        ({"profile": "ds4"}, "incompatible"),
        ({"address": "00:00:00:00:00:00"}, "incompatible"),
        ({"address": "02:00:00:00:00:01\n"}, "incompatible"),
    ],
)
def test_incompatible_or_busy_blocks_adoption(data, expected):
    b, c = system()
    c.report.update(data)
    assert b.refresh().state == expected
    with pytest.raises(ValueError):
        b.begin(PAD)
    assert all(op == "S" for _, op in c.requests)
    assert not b.view(PAD)["ready"]
    assert not c.setup_calls


@pytest.mark.parametrize("data", [b"{}", b"[]", b'{"OK":1}', b'{"OK":true,"OK":false}', b"\xff"])
def test_rejects_ambiguous_response(data):
    with pytest.raises(broker.BridgeFailure, match="BAD_RESPONSE"):
        broker.decode(data)


def test_setup_reserved_no_duplicate_prompts_and_failure_releases_lock():
    b, c = system()
    c.pid = None
    execute = b.reserve("install", PAD)
    assert b.view(PAD)["pending"] and not c.setup_calls
    with pytest.raises(ValueError):
        b.reserve("install", PAD)
    with pytest.raises(ValueError):
        b.begin(PAD)
    c.setup_result = 18
    with pytest.raises(ValueError, match="权限"):
        execute()
    assert not b.view(PAD)["pending"]
    assert c.setup_calls == [["install", PAD.address, PAD.profile]]
    c.setup_result = 0
    b.reserve("install", PAD)()
    assert b.view(PAD)["ready"]
    b.reserve("remove", None)()
    assert not b.view()["installed"]
    assert c.setup_calls[-1] == ["remove"]


def test_retired_session_cannot_send_release_to_new_instance():
    b, c = system()
    session = b.begin(PAD)
    c.pid += 1
    b.refresh()
    with pytest.raises(broker.BridgeFailure, match="NOT_OWNED"):
        b.command(session, "detach")
    assert all(op == "S" for _, op in c.requests)


def test_setup_route_is_local_fixed_and_explicit(tmp_path, monkeypatch):
    b, c = system()
    c.pid = None
    root = Path(__file__).resolve().parents[1]
    library = server.Library(tmp_path, root=tmp_path, scanner=lambda: [], capabilities={})
    monkeypatch.setattr(server, "Library", lambda *_: library)
    monkeypatch.setattr(server, "Broker", lambda: b)
    monkeypatch.setattr(server, "LocalUser", lambda: None)
    monkeypatch.setattr(server.Engine, "start", lambda self: None)
    monkeypatch.setattr(server.Engine, "stop", lambda self: None)
    monkeypatch.setattr(server.GameRouter, "start", lambda self: None)
    app = server.create_app(root, tmp_path, hardware=True)
    bridge = app.state.bridge
    bridge.directory = tmp_path / "vDS"
    bridge.directory.mkdir()
    bridge.ctl.touch()
    bridge.admin = False
    device = app.state.engine.device
    device.bt, device.pid, device.address = True, 0x0CE6, PAD.address
    device.status.update(connected=True, transport="Bluetooth")
    endpoint = "/api/native/setup"
    with TestClient(app) as client:
        assert client.post(endpoint, json={"action": "install"}).status_code == 403
        client.headers.update({"X-DSAny-Token": app.state.token})
        for body in (
            {},
            {"action": "attach"},
            {"action": "install", "arguments": []},
            {"action": "install", "path": "program"},
            {"action": "install", "address": OTHER.address},
            {"action": "install", "start_at_login": 1},
        ):
            assert client.post(endpoint, json=body).status_code == 422
        app.state.router.current = 1234
        assert client.post(endpoint, json={"action": "install"}).status_code == 409
        app.state.router.current = None
        device.status.update(connected=False)
        assert client.post(endpoint, json={"action": "install"}).status_code == 409
        device.status.update(connected=True)
        assert c.setup_calls == []
        assert client.post(endpoint, json={"action": "install"}).status_code == 200
        status = client.get("/api/status").json()["native"]
        assert status["can_bridge"] and not status["needs_admin"] and not status["admin"]
        assert PAD.address not in str(status)
        # No endpoint may relaunch the whole console as an administrator.
        assert client.post("/api/native/authorize", json={}).status_code == 404
        assert client.post("/api/native/install", json={}).status_code == 404
        assert c.setup_calls == [["install", PAD.address, PAD.profile]]
        device.status.update(connected=False)
        assert client.post(endpoint, json={"action": "remove"}).status_code == 200
        assert c.setup_calls[-1] == ["remove"]


def test_setup_absent_never_launches(tmp_path):
    assert not broker.setup_verified(tmp_path / "missing")
    b, c = system()
    b.setup_ready = False
    with pytest.raises(ValueError, match="安装包"):
        b.reserve("install", PAD)
    assert not c.setup_calls
