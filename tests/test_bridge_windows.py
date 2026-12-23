"""Real unprivileged Windows IPC with a synthetic controller and private test pipe."""

import ctypes as ct
import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from dsany.bridge_win import BridgeFailure, WindowsChannel
from dsany.broker import Binding, Broker, decode
from dsany.local_user import LocalUser

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows IPC")
ROOT = Path(__file__).resolve().parents[1]
PAD = Binding("02:00:00:00:00:01", "ds5")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    build = importlib.util.spec_from_file_location("build_bridge", ROOT / "scripts/build-bridge.py")
    module = importlib.util.module_from_spec(build)
    build.loader.exec_module(module)
    executable = tmp_path_factory.mktemp("ipc") / "Bridge.SelfTest.exe"
    module.selftest(executable)
    return executable


class LocalChannel(WindowsChannel):
    def __init__(self, server):
        super().__init__()
        self.process = server
        self.pipe = rf"\\.\pipe\DS4AnyGame.Test.{server.pid}"

    def status(self, name=None):
        return self.process.pid if self.process.poll() is None else 0


@contextmanager
def running(executable, mode="server"):
    with subprocess.Popen(
        [str(executable), mode],
        cwd=ROOT,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as server:
        assert server.stdout.readline().strip() == "READY"
        channel = LocalChannel(server)
        try:
            yield channel
        finally:
            try:
                channel.result = server.communicate("\n", timeout=5)[0].strip()
            except subprocess.TimeoutExpired:
                server.kill()  # Only this test fixture's synthetic child.
                raise
            assert server.returncode == 0


def test_ordinary_local_tcp_user_and_absent_peer():
    identity = LocalUser()
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        with socket.create_connection(server.getsockname()) as client, server.accept()[0]:
            port = server.getsockname()[1]
            peer = client.getsockname()[1]
            assert identity.allows(port, peer)
            assert not identity.allows(0, peer)
            identity._account = b"another-sid"
            assert not identity.allows(port, peer)


def test_service_session_repeated_transitions_and_last_release(harness):
    with running(harness) as channel:
        broker = Broker(channel)
        for _ in range(4):
            session = broker.begin(PAD)
            assert broker.command(session, "list-targets")[0]["online"]
            assert broker.command(session, "list") == []
            assert broker.command(session, "attach")[0]["profile"] == "ds5"
            assert broker.command(session, "list")[0]["managed"]
            assert broker.command(session, "detach")[0]["OK"]
        broker.command(broker.begin(PAD), "attach")
    assert channel.result == "END 5 5"


def test_other_user_cannot_reach_local_pipe(harness):
    with running(harness, "other") as channel:
        with pytest.raises(BridgeFailure, match="UNAUTHORIZED"):
            channel.call("S", channel.status(), 1)
    assert channel.result == "END 0 0"


def test_enrolled_client_cannot_request_generic_write_or_another_pipe_instance(harness):
    with running(harness) as channel:
        # FILE_CREATE_PIPE_INSTANCE is a server-side check. CreateFile opens
        # a client, so testing that bit on CreateFile would be inconclusive.
        handle = channel._file(channel.pipe, 0x40000000, 0, None, 3, 0x40110000, None)
        assert handle == ct.c_void_p(-1).value and ct.get_last_error() == 5
        create = ct.WinDLL("kernel32", use_last_error=True).CreateNamedPipeW
        create.restype = ct.c_void_p
        create.argtypes = [ct.c_wchar_p, *([ct.c_uint32] * 6), ct.c_void_p]
        second = create(channel.pipe, 3, 0xE, 2, 1024, 1024, 400, None)
        if second != ct.c_void_p(-1).value:
            channel._close(second)
            pytest.fail("Unexpected additional pipe instance")
        assert ct.get_last_error() in (5, 231)
        assert Broker(channel).begin(PAD)
    assert channel.result == "END 0 0"


def test_server_pid_pinned_before_send(harness):
    with running(harness) as channel:
        with pytest.raises(BridgeFailure, match="SERVER_ID"):
            channel.call("A", os.getpid(), 1)
        assert Broker(channel).begin(PAD)
    assert channel.result == "END 0 0"


def test_invalid_and_stalled_messages_do_not_block_handler(harness):
    with running(harness) as channel:
        for packet in (b"DSB1:DA", b"DSB1:Z", b"X" * 256, None):
            handle = channel._connect(time.monotonic() + 2, channel.status())
            try:
                if packet:
                    deadline = time.monotonic() + 1
                    channel._io(handle, channel._write, packet, len(packet), deadline)
                    if len(packet) <= 32:
                        reply = ct.create_string_buffer(512)
                        size = channel._io(handle, channel._read, reply, 512, deadline)
                        assert json.loads(reply.raw[:size])["error"] == "INVALID_REQUEST"
                else:
                    with pytest.raises(BridgeFailure, match="PIPE_TIMEOUT"):
                        channel._io(
                            handle,
                            channel._read,
                            ct.create_string_buffer(512),
                            512,
                            time.monotonic() + 0.04,
                        )
                    time.sleep(0.55)
            finally:
                channel._close(handle)
        assert Broker(channel).begin(PAD)
    assert channel.result == "END 0 0"


def test_crashed_client_cannot_transfer_lease_and_release_is_automatic(harness):
    client_code = r"""
import os, sys
from dsany.bridge_win import WindowsChannel
client = WindowsChannel()
pid = int(sys.argv[1])
client.pipe = rf"\\.\pipe\DS4AnyGame.Test.{pid}"
client.status = lambda: pid
assert b'"OK":true' in client.call("A", pid, 2)
print("ACQUIRED", flush=True)
sys.stdin.readline()
os._exit(0)
"""
    with running(harness) as channel:
        broker = Broker(channel)
        with subprocess.Popen(
            [sys.executable, "-c", client_code, str(channel.status())],
            cwd=ROOT,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as client:
            try:
                assert client.stdout.readline().strip() == "ACQUIRED"
                assert broker.refresh().busy
                with pytest.raises(BridgeFailure, match="BUSY"):
                    decode(channel.call("D", channel.status(), 1))
            finally:
                client.communicate("\n", timeout=3)
        deadline = time.monotonic() + 3
        while broker.refresh().busy and time.monotonic() < deadline:
            time.sleep(0.06)
        assert broker.command(broker.begin(PAD), "list") == []
    assert channel.result == "END 1 1"


def test_two_cold_ordinary_consoles_cycle_real_ipc_with_mock_usb(harness):
    if ct.windll.shell32.IsUserAnAdmin():
        pytest.skip("This test specifically requires a standard token")
    with running(harness) as channel:
        for _ in range(2):
            result = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(ROOT / "tests/bridge_console.py"),
                    str(channel.status()),
                ],
                cwd=ROOT,
                creationflags=subprocess.CREATE_NO_WINDOW,
                capture_output=True,
                encoding="utf-8",
                timeout=15,
            )
            assert result.returncode == 0 and result.stdout.strip() == "OK", result.stderr
            health = Broker(channel).refresh()
            assert health.state == "ready" and not health.owned and not health.cleanup
    assert channel.result == "END 6 6"
