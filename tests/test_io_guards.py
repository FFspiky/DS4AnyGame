import json
import socket
import struct
import time
import zlib

import pytest

from dsany.device import KEEPALIVE_SECONDS
from dsany.engine import Engine
from dsany.events import DsxState
from dsany.protocol import OFF, bow, feedback, keepalive_report, scale_trigger, vibration, weapon
from dsany.telemetry import parse_forza


def horizon(stamp=1, car=20, active=True):
    data = bytearray(324)
    struct.pack_into("<iIfff", data, 0, int(active), stamp, 8000.0, 800.0, 5000.0)
    struct.pack_into("<i", data, 212, car)
    struct.pack_into("<f", data, 256, 25.0)
    data[315] = 120
    data[319] = 3
    return data


def f1(frame=15):
    data = bytearray(1352)
    struct.pack_into(
        "<HBBBBBQfIIBB", data, 0, 2025, 25, 1, 0, 1, 6, 123, frame / 60, frame, frame, 0, 255
    )
    struct.pack_into("<HfffBbHBB", data, 29, 160, 0.4, 0.15, 0.15, 0, 5, 10500, 0, 65)
    return data


@pytest.mark.parametrize("seq", [0, 15, 16, 241])
def test_keepalive_never_enables_control_fields(seq):
    packet = keepalive_report(seq)
    assert len(packet) == 78
    assert packet[:3] == bytes((49, seq % 16 * 16, 16))
    assert not any(packet[3:-4])
    assert int.from_bytes(packet[-4:], "little") == zlib.crc32(b"\xa2" + packet[:-4])


def test_keepalive_only_after_idle_and_only_over_bt(tmp_path, monkeypatch):
    e = Engine(tmp_path)
    worker = e.device
    worker.last_write = 5.0
    writes = []
    monkeypatch.setattr(worker, "_write", writes.append)
    worker._keep_alive(5 + KEEPALIVE_SECONDS - 0.01)
    assert not writes
    worker._keep_alive(5 + KEEPALIVE_SECONDS)
    assert writes == [keepalive_report()] and worker.status["keepalives"] == 1
    e.keep_alive = False
    worker._keep_alive(100)
    e.keep_alive = True
    worker.bt = False
    worker._keep_alive(101)
    assert len(writes) == 1


@pytest.mark.parametrize("raw", [feedback(3, 8), weapon(2, 7, 6), bow(1, 6, 8, 6), vibration(4, 5, 38)])
def test_trigger_strength_keeps_geometry_and_rate(raw):
    assert scale_trigger(raw, 0) == OFF
    assert scale_trigger(raw, 1) == raw
    scaled = scale_trigger(raw, 0.45)
    assert scaled[:3] == raw[:3] and scaled[9] == raw[9] and scaled != raw


def test_frozen_vehicle_never_rearms_after_ttl_and_recovers_on_progress(tmp_path):
    e = Engine(tmp_path)
    e.receivers.receive("forza", horizon(32), e.sources["forza"])
    e.forza_at -= 5
    e.receivers.receive("forza", horizon(32), e.sources["forza"])
    assert e.render(time.monotonic()).source == "idle"
    e.receivers.receive("forza", horizon(33), e.sources["forza"])
    assert e.render(time.monotonic()).source == "forza"
    e.receivers.receive("forza", horizon(33, active=False), e.sources["forza"])
    assert e.render(time.monotonic()).left == OFF


def test_racing_feeds_cannot_steal_active_vehicle(tmp_path):
    e = Engine(tmp_path)
    e.restrict_sources = True
    e.set_context({"steam_id": 3059520, "adapter": "f1"})
    e.game_profile = "racing"
    e.receivers.receive("f1", f1(), e.sources["f1"])
    assert e.render(time.monotonic()).source == "f1"
    e.receivers.receive("forza", horizon(93), e.sources["forza"])
    assert e.telemetry["speed"] == 160
    assert not e.accept_vehicle("assetto", parse_forza(horizon()), time.monotonic())
    e.set_context({"steam_id": 244210, "adapter": "assetto"})
    assert e.render(time.monotonic()).source == "idle"
    assert e.accept_vehicle("assetto", parse_forza(horizon()), time.monotonic())
    assert e.render(time.monotonic()).source == "assetto"
    e.set_context({"steam_id": 1659420, "adapter": None})
    e.game_profile = "auto"
    assert not e.accept_vehicle("forza", parse_forza(horizon()), time.monotonic())


def test_port_collision_preserves_previous_listener_and_settings(tmp_path):
    e = Engine(tmp_path)
    dst = e.receivers
    dst.running = True
    e.save()
    old = (tmp_path / "settings.json").read_bytes()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as busy:
            busy.bind(("127.0.0.1", 0))
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.bind(("127.0.0.1", 0))
                old_port = probe.getsockname()[1]
            dst.bind("forza", old_port)
            original = dst.sockets["forza"]
            with pytest.raises(OSError):
                e.configure({"forza_port": busy.getsockname()[1]})
            with pytest.raises(ValueError):
                e.configure({"f1_port": old_port})
            assert dst.sockets["forza"] is original
            assert original.getsockname()[1] == old_port and dst.sources["forza"]["bound"]
            assert (tmp_path / "settings.json").read_bytes() == old
    finally:
        e.stop()


def test_invalid_udp_does_not_kill_receiver_or_retain_test(tmp_path):
    e = Engine(tmp_path)
    e.receivers.running = True
    try:
        e.receivers.bind("events", 0)
        addr = e.receivers.sockets["events"].getsockname()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.sendto(b"[" * 1250 + b"]" * 1250, addr)
            client.sendto(b"{bad-json", addr)
            client.sendto(b'{"game":"offline","event":"bow_draw","draw":0.7}', addr)
        for _ in range(75):
            if e.sources["events"]["packets"] > 0:
                break
            time.sleep(0.01)
        assert e.sources["events"]["rejected"] == 2
        assert e.render(time.monotonic()).right[0] == 0x22
        e.emergency_stop(persist=True)
        assert e.render(time.monotonic()).right == OFF
        e.device.status["connected"] = True
        with pytest.raises(ValueError):
            e.test_effect("left")
        assert not Engine(tmp_path).enabled
    finally:
        e.stop()


def test_dsx_ping_and_later_led_do_not_retain_trigger():
    dsx = DsxState()

    def issue(kind, params, now):
        return dsx.accept(
            json.dumps({"instructions": [{"type": kind, "parameters": params}]}).encode(), now
        )

    issue(1, [0, 2, 14, 1, 7, 3, 4], 50)
    assert dsx.render(50.1).right != OFF
    issue(0, [], 52.9)
    assert dsx.render(53.01) is None
    issue(2, [0, 1, 2, 3], 60)
    assert dsx.render(60.1).right == OFF
