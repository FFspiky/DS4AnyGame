"""Fake, public-asset-free slot icons and a simulated engine round trip."""

import json
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from dsany import engine
from dsany.equipment import BOXES, CATEGORIES, Equipment, Mark, fingerprint, resistance, similarity
from dsany.game_signals import Target
from dsany.hud import Reader
from dsany.protocol import OFF

TOKEN = "7" * 64


def _icon(mode=0):
    y, x = np.mgrid[:64, :56]
    a = np.full((64, 56, 3), 18, dtype=np.uint8)
    if mode == 0:
        a[(abs(x + y * 0.72 - 48) < 6) & (y >= 5)] = (210, 180, 130)
        a[(y > 40) & (y < 46) & (x < 39)] = (158, 121, 100)
    else:
        a[(x - 28) ** 2 + (y - 32) ** 2 < 24**2] = (138, 148, 163)
        a[(x - 28) ** 2 + (y - 32) ** 2 < 12**2] = (76, 86, 99)
    return a


def _gauges():
    a = np.full((56, 801, 3), 12, dtype=np.uint8)
    for y, rgb in ((13, [95, 27, 21]), (29, [23, 68, 86]), (45, [33, 74, 51])):
        a[y - 3 : y + 4, 16:176] = rgb
    return a


def _learn(eq, side, category, t, mode=0):
    eq.control("learn", side, category, TOKEN, t)
    for i in range(19):
        eq.observe({side: fingerprint(_icon(mode))}, TOKEN, t + i * 0.05)
    assert not eq.learning


def test_similarity_quality_noise_and_invalid_shapes():
    a, b = _icon(), _icon(1)
    fa, fb = fingerprint(a), fingerprint(b)
    assert fa and fb and similarity(fa, fb) < 0.50
    assert similarity(fa, fa) == 1
    for noise in (a * 0.85, a * 1.1, np.roll(a, 1, axis=0)):
        assert similarity(fa, fingerprint(noise)) >= 0.80
    assert fingerprint(a[:, :53]) is None
    assert fingerprint(a * 0) is None
    assert fingerprint(np.tile([255, 245, 255], (64, 56, 1))) is None
    assert not similarity(None, None)


@pytest.mark.parametrize("kind", list(CATEGORIES))
def test_all_kinds_require_explicit_choice_and_two_matches(tmp_path, kind):
    eq = Equipment(tmp_path)
    with pytest.raises(ValueError):
        eq.control("learn", "right", kind, None, 0)
    _learn(eq, "right", kind, 10)
    eq.observe({"right": fingerprint(_icon())}, TOKEN, 11.20)
    assert eq.matches == {}
    eq.observe({"right": fingerprint(_icon())}, TOKEN, 11.25)
    assert eq.status(TOKEN, 11.26)["right"] == CATEGORIES[kind]
    assert resistance(kind) != OFF
    eq.observe({}, TOKEN, 11.30)
    assert not eq.matches
    assert eq.sides("a" * 64, 11.30) == ()


def test_persistence_no_frames_or_paths_and_explicit_erase(tmp_path):
    lock = threading.RLock()
    eq = Equipment(tmp_path)
    _learn(eq, "left", "shield", 5, 1)
    _learn(eq, "right", "blade", 7)
    _learn(eq, "right", "heavy", 9)
    assert len(eq.marks) == 2
    eq.save(lock)
    path = tmp_path / "equipment.json"
    raw = path.read_text()
    data = json.loads(raw)
    assert data.keys() == {"install", "marks", "format"}
    assert len(data["marks"]) == 2
    assert str(tmp_path) not in raw and len(raw) < 640
    assert all(len(a) == len(b) == 100 for _, _, a, b in data["marks"])
    fresh = Equipment(tmp_path)
    assert fresh.marks == eq.marks
    assert fresh.sides(TOKEN, 12) == ("left", "right")
    with pytest.raises(ValueError):
        fresh.control("learn", "left", "blade", "2" * 64, 13)
    fresh.control("clear", None, None, None, 14)
    fresh.save(lock)
    assert not path.exists()
    assert not Equipment(tmp_path).marks


def test_deadline_missing_frame_and_moving_icons_do_not_persist(tmp_path):
    eq = Equipment(tmp_path)
    eq.control("learn", "left", "shield", TOKEN, 0)
    a, b = fingerprint(_icon()), fingerprint(_icon(1))
    for frame in range(33):
        eq.observe({"left": a if frame % 2 else b}, TOKEN, frame * 0.05)
    assert not eq.marks and eq.learning
    eq.observe({}, TOKEN, 4)
    eq.observe({"left": a}, TOKEN, 8)
    assert eq.status(TOKEN, 20.1)["learning"] is False
    assert not eq.marks and not eq.sides(TOKEN, 20.1)
    eq.control("learn", "left", "shield", TOKEN, 21)
    eq.control("cancel", None, None, TOKEN, 22)
    assert not eq.learning and not eq.sides(TOKEN, 23)


def test_corrupt_or_ambiguous_entries_fail_quiet(tmp_path):
    f = tmp_path / "equipment.json"
    item = Mark("left", "shield", fingerprint(_icon())).public_file()
    for bad in (
        None,
        {},
        [item] * 13,
        [item[:2] + ["0" * 100, "0" * 100]],
        [["right", "invalid", *item[2:]]],
    ):
        f.write_text(json.dumps(dict(format=1, install=TOKEN, marks=bad)))
        assert not Equipment(tmp_path).marks
    eq = Equipment(tmp_path)
    a = fingerprint(_icon())
    eq.marks = (Mark("left", "blade", a), Mark("left", "shield", a))
    assert eq._classify("left", a) is None


def test_learning_poll_to_actual_trigger_bytes_and_revocation(tmp_path, monkeypatch):
    e = engine.Engine(tmp_path)
    e.device.status.update(connected=True, transport="Bluetooth")
    e.set_context(dict(id=1245620))
    e.mode = "xinput"
    e.game_profile = "auto"
    e.restrict_sources = True
    target = Target(1245620, "eldenring", tmp_path, True, TOKEN)
    e.select_signals(target)
    hub = e.signal_hub
    r = Reader("eldenring")
    r.configure(tmp_path)
    hub.reader = r
    clock = SimpleNamespace(now=20.0)
    monkeypatch.setattr(engine, "time", SimpleNamespace(monotonic=lambda: clock.now))
    capture = []

    def read(path, boxes):
        capture.append(boxes)
        rows = [
            _gauges(),
            *[np.zeros((45, 164, 3), np.uint8) for _ in range(2)],
            np.zeros((54, 84, 3), np.uint8),
        ]
        if len(boxes) > 4:
            assert boxes[4:] == (BOXES["right"],)
            rows.append(_icon())
        return rows

    r.screen = SimpleNamespace(read=read)
    e.poll_title(hub)
    assert len(capture[-1]) == 4
    e.configure_equipment("learn", "right", "bow")
    for i in range(23):
        clock.now = 20.05 + i * 0.05
        e.poll_title(hub)
    assert e.equipment.matches == {"right": "bow"}
    assert len(capture[-1]) == 5
    assert (tmp_path / "equipment.json").exists()
    effect = e.resolve(clock.now)
    assert effect.source == "eldenring" and "右手弓" in effect.label
    assert effect.right[0] == 0x22 and effect.left == OFF
    assert effect.amplitude_l == effect.amplitude_r == 0
    assert not hub.pulses
    r.screen = SimpleNamespace(read=lambda *_: None)
    clock.now += 0.05
    e.poll_title(hub)
    assert not hub.state and e.resolve(clock.now).right == OFF
    assert not e.equipment.matches
    r.screen = SimpleNamespace(read=read)
    e.configure_equipment("clear", None, None)
    e.poll_title(hub)
    assert len(capture[-1]) == 4 and not e.equipment.matches
    e.configure_equipment("learn", "left", "blade")
    e.select_signals(None)
    assert not e.equipment.learning
    assert not e.equipment_id()
    e.poll_title(hub)
    assert len(capture[-1]) == 4


def test_no_icon_fingerprint_without_gauges(tmp_path):
    r = Reader("eldenring")
    r.configure(tmp_path)
    r.screen = SimpleNamespace(read=lambda *_: [_gauges() * 0, _icon()])
    assert r.poll(10, ("right",)) == []
    assert r.icons == {}
