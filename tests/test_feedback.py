import json
import struct

import pytest

from dsany.engine import Engine
from dsany.events import DsxState, SemanticEffects, decode_event
from dsany.protocol import OFF
from dsany.telemetry import ForzaEffects, parse_forza


def packet(active=1, brake=160, gear=3):
    p = bytearray(324)
    struct.pack_into("<i", p, 0, active)
    struct.pack_into("<I", p, 4, 123)
    for offset, value in [(8, 8000), (16, 4500), (256, 20), (84, 1.5)]:
        struct.pack_into("<f", p, offset, value)
    p[315] = 200
    p[316] = brake
    p[319] = gear
    return p


def test_forza_telemetry_values_and_abs():
    t = parse_forza(packet())
    assert t["speed"] == 72 and t["gear"] == 3
    fx = ForzaEffects().update(t, 10)
    assert fx.left[0] == 0x26 and "ABS" in fx.label
    assert ForzaEffects().update(parse_forza(packet(active=0)), 11).left == OFF


def test_bad_packets_and_nan_rejected():
    with pytest.raises(ValueError):
        parse_forza(bytes(325))
    p = packet()
    struct.pack_into("<f", p, 256, float("nan"))
    with pytest.raises(ValueError):
        parse_forza(p)


def test_telemetry_timeout_and_stop_release(tmp_path):
    engine = Engine(tmp_path)
    engine.telemetry = parse_forza(packet())
    engine.forza_at = 100
    assert engine.render(100.1).left != OFF
    assert engine.render(100.76).left == OFF
    engine.forza_at = 101
    engine.emergency_stop()
    assert engine.render(101).left == OFF
    assert not any(engine.waveform(engine.render(101), 101))


def test_game_events_are_stateful_but_expire():
    e = SemanticEffects()
    data = decode_event(json.dumps({"game": "rdr2", "event": "bow_draw", "draw": 0.8}).encode())
    e.accept(data, 100)
    assert e.render(100.1).right[0] == 0x22
    assert e.render(102.1) is None
    e.accept(decode_event(b'{"game":"rdr2","event":"bow_release"}'), 103)
    assert e.render(103.01).right == OFF and e.render(103.01).amplitude_r > 0
    assert e.render(103.2).amplitude_r == 0


def test_untrusted_events_rejected():
    for obj in [
        {},
        {"game": "rdr2", "event": "fire", "intensity": float("inf")},
        {"game": "rdr2", "event": "arbitrary"},
        {"game": "", "event": "fire"},
    ]:
        with pytest.raises(ValueError):
            decode_event(json.dumps(obj).encode())


def test_dsx_independent_channels_and_expiry():
    ds = DsxState()
    payload = {
        "instructions": [
            {"type": 1, "parameters": [0, 2, 14, 1, 7, 3, 3]},
            {"type": 2, "parameters": [0, 10, 20, 30]},
            {"type": 1, "parameters": [1, 1, 21, 0, 8]},
        ]
    }
    assert ds.accept(json.dumps(payload).encode(), 10) == (2, 1)
    fx = ds.render(11)
    assert fx.right[0] == 0x22 and fx.left == OFF and fx.color == (10, 20, 30)
    assert ds.render(13.1) is None


def test_real_event_source_wins_over_preset_and_racing(tmp_path):
    engine = Engine(tmp_path)
    engine.telemetry = parse_forza(packet())
    engine.forza_at = 10
    engine.semantic.accept(decode_event(b'{"event":"state","game":"rdr2","weapon":"pistol"}'), 10)
    assert engine.render(10.1).source == "events"
