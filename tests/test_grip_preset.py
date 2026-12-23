"""Legacy DSX typed motor bursts, mapped to the physical haptics transport."""

import json

import pytest

from dsany.engine import Engine
from dsany.events import DsxState
from dsany.protocol import OFF, haptics_report


def packet(*parameters, kind=10):
    return json.dumps({"Instructions": [{"Type": kind, "Parameters": list(parameters)}]}).encode()


@pytest.mark.parametrize("form", range(6))
def test_limited_hid_chunk_and_finish(form, tmp_path):
    e = Engine(tmp_path)
    assert e.dsx.accept(packet(-1, 1, form, 120, 128, 55), 10) == (1, 0)
    fx = e.render(10)
    assert fx.source == "dsx" and fx.left == fx.right == OFF
    chunk = e.waveform(fx, 10)
    assert len(chunk) == 64 and chunk[::2] == chunk[1::2]
    assert any(chunk) and all(abs(x) <= 28 for x in chunk)
    assert haptics_report(chunk)[0] == 0x32
    assert e.waveform(e.render(10.054), 10.054)[8:] == [0] * 56
    assert e.render(10.056).source == "idle"
    assert e.waveform(fx, 10.056) == [0] * 64


def test_stop_and_zero_do_not_latch_or_renew_trigger_settings():
    ds = DsxState()
    assert ds.accept(packet(0, 2, 14, 1, 7, 3, 3, kind=1), 10) == (1, 0)
    assert ds.accept(packet(-1, 1, 4, 65, 126, 5000), 12) == (1, 0)
    assert ds.render(12.1).right != OFF
    assert ds.render(13.1).right == OFF
    assert ds.accept(packet(kind=0), 14) == (1, 0)
    assert ds.render(14).amplitude_l > 0
    assert ds.accept(packet(-1, 0), 14.1) == (1, 0)
    assert ds.render(14.11) is None
    ds.accept(packet(0, 1, 2, 150, 255, 70), 15)
    ds.accept(packet(0, 1, 2, 150, 0, 70), 15.01)
    assert ds.render(15.02) is None


@pytest.mark.parametrize(
    "args",
    [
        (1, 0),
        (0, 2, 1, 100, 80, 50),
        (0, 1),
        (-1, 0, 0),
        (0, 1, -1, 150, 52, 90),
        (0, 1, 0, 501, 62, 400),
        (0, 1, 1, 130, 256, 40),
        (0, 1, 0, 100, 120, 5001),
        (0, 1, True, 100, 130, 90),
        (0, 1, 1, 83.5, 0, 150),
        (0, 1, 6, 185, 1, 180),
    ],
)
def test_only_bounded_fixed_patterns(args):
    ds = DsxState()
    assert ds.accept(packet(*args), 1) == (0, 1)
    assert ds.render(1.01) is None


def test_user_strength_still_dominates(tmp_path):
    e = Engine(tmp_path)
    e.strength = 0
    e.dsx.accept(packet(0, 1, 3, 100, 255, 200), 1)
    assert e.waveform(e.render(1), 1) == [0] * 64
    e.mode = "native"
    assert e.render(1.01).source == "native"
    e.set_context(None)
    assert e.dsx.render(1.02) is None
