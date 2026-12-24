"""Checks for opt-in game demonstrations, separate from live telemetry and controller inputs."""

import pytest

from dsany.engine import Engine
from dsany.game_signals import TITLES, Session
from dsany.protocol import OFF
from dsany.signal_preview import LABELS, render


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("demo_sekiro", {5}),
        ("demo_sekiro_combat", {5}),
        ("demo_eldenring", {5, 0x22}),
        ("demo_wukong", {5, 0x21}),
        ("demo_titanfall2", {0x25, 0x26}),
        ("demo_sekiro_extra", {5}),
        ("demo_eldenring_extra", {5, 0x21}),
        ("demo_eldenring_combat", {5, 0x21}),
        ("demo_eldenring_archery", {5, 0x21}),
        ("demo_wukong_extra", {5}),
        ("demo_titanfall2_extra", {5}),
    ],
)
def test_demo_calls_same_renderer_without_touching_sources(kind, expected, tmp_path, monkeypatch):
    assert set(LABELS) == {"demo_sekiro_combat", "demo_eldenring_combat", "demo_eldenring_archery"} | {
        "demo_" + tag + suffix for tag in TITLES.values() for suffix in ("", "_extra")
    }

    def fail(*_):
        raise AssertionError("a demo tried to poll the game")

    monkeypatch.setattr(Session, "poll", fail)
    frames = [render(kind, i / 100) for i in range(150)]
    assert {f.right[0] for f in frames} == expected
    left, right = max(f.amplitude_l for f in frames), max(f.amplitude_r for f in frames)
    if kind == "demo_eldenring_extra":
        assert 0.15 < left < 0.20 and 0.45 < right < 0.50
        assert frames[50].right != OFF and frames[110].right == OFF
    else:
        assert left > 0.2 and right > 0.2
    assert all(f.source == "test" and "模拟" in f.label for f in frames)
    assert not frames[-1].amplitude_l and not frames[-1].amplitude_r
    e = Engine(tmp_path)
    e.device.status.update(connected=True, transport="Bluetooth")
    e.test_effect(kind)
    t = e.preview_until
    assert e.resolve(t - 0.31).source == "test"
    assert not e.signal_hub and not e.equipment.marks and not e.status()["reception"]
    assert e.resolve(t).right == OFF
    assert e.resolve(t).source == "idle"
    assert not e.preview and not list(tmp_path.iterdir())
    e.mode = "native"
    with pytest.raises(ValueError):
        e.test_effect(kind)
    assert e.resolve(t + 0.1).source == "native"


def test_signal_demo_stops_when_game_context_changes(tmp_path):
    e = Engine(tmp_path)
    e.device.status.update(connected=True, transport="Bluetooth")
    e.test_effect("demo_titanfall2")
    t = e.preview_until
    assert e.render(t - 0.31).amplitude_r > 0
    e.set_context({"id": 814380})
    assert not e.preview and e.resolve(t - 0.30).source == "idle"
    with pytest.raises(ValueError):
        e.test_effect("demo_custom")
