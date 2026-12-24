"""No process or game access. Model wire corruption, timing and consent transitions."""

import struct
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from dsany import elden_build, eldenring
from dsany import elden_stream as wire
from dsany.elden_stream import Batch, Clip, Sample
from dsany.game_signals import Reception, Session, Target
from dsany.generic import Motor
from dsany.protocol import OFF


def image(head=18, count=16, tick=2500):
    buf = bytearray(wire.SIZE)
    wire.HEADER.pack_into(buf, 0, b"DER1", head)
    for i in range(max(1, head - count + 1), head + 1):
        words = [0] * 64
        words[0:7] = [i, (tick - (head - i) * 16) & wire.MASK, 313, 1, 1, 900, 1000]
        words[11:19] = [330000, 410002, 69, 7, 1, 1, 3000, 4]
        words[19:26] = [2, 300, 600, 1, 1001, 5800, 4]
        words[26:28] = [2, 3]
        words[34:37] = [20_030500, 150, 600]
        words[58:62] = [1, 2, 5, 1]
        words[63] = i
        wire.RECORD.pack_into(buf, 8 + (i % 16) * 256, *words)
    return buf


def mutate(buf, index, v, head=18):
    struct.pack_into("<I", buf, 8 + (head % 16) * 256 + index * 4, v)
    return buf


def test_wire_contract_baseline_no_backlog_and_duplicates():
    data = image()
    assert len(data) == 4104
    first = wire.decode(data, 313, 2501)
    assert first.discontinuity and first.age == 1 and len(first.samples) == 1
    s = first.samples[0]
    assert (s.hp, s.left, s.left_type, s.right_type, s.guard, s.style) == (900, 330000, 69, 7, True, 1)
    assert s.queue[s.read] == Clip(20_030500, 150, 600)
    assert (s.target, s.target_source, s.target_anim, s.arrows, s.target_level) == (2, 1, 5800, 4, 5)
    assert not wire.decode(data, 313, 2504, 18).samples
    batch = wire.decode(data, 313, 2506, 15)
    assert not batch.discontinuity and [s.stamp for s in batch.samples] == [2468, 2484, 2500]
    for previous in (1, 2, 100, wire.MASK):
        result = wire.decode(data, 313, 2504, previous)
        assert result.discontinuity and len(result.samples) == 1


@pytest.mark.parametrize(
    "index,v",
    [
        (0, 0),
        (63, 17),
        (1, 2501),
        (1, 2300),
        (2, 0),
        (3, 0),
        (3, 2),
        (3, 5),
        (4, 0),
        (5, 1001),
        (6, 0),
        (6, 1_000_001),
        (11, 0xFFFFFFFF),
        (13, 0xFFFFFFFF),
        (15, 4),
        (16, 4),
        (20, 601),
        (21, 0),
        (22, 3),
        (26, 10),
        (27, 10),
        (34, 0xFFFFFFFF),
        (35, 0xFFFFFFFF),
        (36, 0xFFFFFFFF),
        (58, 2),
        (59, 256),
        (60, 256),
        (62, 0xFFFFFFFF),
    ],
)
def test_invalid_frames_never_reach_feedback(index, v):
    with pytest.raises(ValueError):
        wire.decode(mutate(image(), index, v), 313, 2500, 17)


def test_wrap_torn_slot_and_unknown_headers():
    assert wire.decode(image(tick=wire.MASK - 4), 313, 8, 17).age == 13
    assert wire.decode(image(1, 1), 313, 2512, wire.MASK).discontinuity
    for bad in (image()[:-1], b"DER2" + image()[4:], bytes(wire.SIZE), mutate(image(), 63, 0, 17)):
        with pytest.raises(ValueError):
            wire.decode(bad, 313, 2500, 16)
    with pytest.raises(ValueError):
        wire.decode(image(), 777, 2500)
    with pytest.raises(ValueError):
        wire.decode(mutate(image(), 1, 2499, 16), 313, 2500, 15)


@pytest.mark.parametrize("reason", [2, 3, 4, 5])
def test_no_residual_payload_on_inactive(reason):
    data = image()
    i = 8 + 2 * 256
    data[i + 16 : i + 252] = bytes(236)
    assert wire.decode(mutate(data, 3, reason), 313, 2500, 17).samples == (reason,)


class Stub:
    def __init__(self, *items):
        self.calls = []
        self.items = iter(items)

    def poll(self, pid, previous):
        self.calls.append((pid, previous))
        item = next(self.items)
        if isinstance(item, Exception):
            raise item
        return item


def reader(*items, hud=False):
    r = eldenring.Reader(hud)
    r.configure(Path("GameRoot"))
    r.channel = Stub(*items)
    r.screen = SimpleNamespace(foreground_pid=lambda _: 313)
    return r


def sample(ms=0, ident=0):
    return Sample(ms, 910, 1000, (Clip(ident, 80, 200),), right_type=7, style=3)


def session():
    t = Target(1245620, "eldenring", Path(), True, observer=True)
    return Session(t, Reception())


def test_reader_has_no_pixel_side_effect_and_releases_on_stale_or_focus_loss(monkeypatch):
    monkeypatch.setattr(eldenring.hud, "Reader", lambda *a: pytest.fail("unapproved pixels"))
    r = reader(
        None,
        Batch(4, 0, True, (sample(),)),
        Batch(5, 0, False, (sample(16, 20_032500),)),
        Batch(5, 18, False, ()),
        ValueError(),
        Batch(7, 2, True, (sample(50, 20_032505),)),
    )
    hub = session()
    motors = Motor(), Motor()

    def run(t):
        rows = r.poll(t)
        hub.accept((rows, r.message, r.unavailable), t)
        return hub.render(t, motors)

    assert not run(1)
    assert run(1.01)
    assert run(1.026).right != OFF and hub.state["phase"] == "charge"
    assert "离线插件" in hub.status(1.027)["source"]
    assert run(1.044)
    assert not run(1.055) and not r.monitoring and not hub.state
    assert run(1.067) and not hub.pulses
    r.screen.foreground_pid = lambda _: None
    assert not run(1.079) and not r.active
    assert not r.icons and len(r.channel.calls) == 6
    assert "ms" not in str(hub.reception.snapshot(1245620))


def test_focus_changes_while_reading_never_apply_old_frames():
    r = reader(Batch(2, 0, True, (sample(),)))
    order = iter((313, 314))
    r.screen.foreground_pid = lambda _: next(order)
    assert r.poll(1) == [dict(game="eldenring", event="reset")]
    assert not r.active and not r.head


def test_ambiguous_session_is_not_an_invitation_to_read_pixels(monkeypatch):
    monkeypatch.setattr(eldenring.hud, "Reader", lambda *a: pytest.fail("unwanted HUD"))
    r = reader(
        Batch(1, 0, True, (sample(),)),
        Batch(3, 0, False, (sample(16, 20_030500), 2)),
        Batch(4, 0, False, (3,)),
        Batch(6, 0, False, (2, sample(34, 20_030505))),
        Batch(7, 0, False, (4,)),
        hud=True,
    )
    assert r.poll(1)[-1]["er_live"]
    assert [x["event"] for x in r.poll(1.01)] == ["reset"]
    assert not r.active and "离线" in r.message
    assert r.poll(1.02)[-1]["event"] == "reset"
    assert [x["event"] for x in r.poll(1.04)] == ["reset", "state"]
    assert r.poll(1.05)[-1]["event"] == "reset"


def test_separately_enabled_hud_keeps_its_own_baseline_and_icons(monkeypatch):
    captures = []

    class HUD:
        message = "HUD"
        unavailable = False
        icons = {"right": "test"}

        def __init__(self, tag):
            assert tag == "eldenring"

        def configure(self, root):
            assert root == Path("GameRoot")

        def poll(self, now, sides):
            captures.append((now, sides))
            return [dict(game="eldenring", event="state", reticle=True)]

    monkeypatch.setattr(eldenring.hud, "Reader", HUD)
    r = reader(None, None, Batch(3, 0, True, (sample(),)), OSError(), hud=True)
    assert r.poll(1, ("right",))[-1]["reticle"] and r.icons
    assert r.poll(1.01) == []
    live = r.poll(1.04)
    assert [e["event"] for e in live] == ["reset", "state"] and live[-1]["er_live"]
    assert len(captures) == 1 and not r.icons
    restored = r.poll(1.05, ("right",))
    assert restored[0]["event"] == "reset" and restored[-1]["reticle"]
    assert len(captures) == 2 and not r.active


def test_gap_and_duplicate_frames_do_not_extend_a_stale_trigger():
    hub = session()
    s = sample()
    r = reader(
        Batch(10, 3, True, (s,)),
        Batch(11, 75, False, (sample(20, 20_032500),)),
        Batch(11, 101, False, ()),
        Batch(40, 1, True, (replace(s, stamp=240, hp=300),)),
    )
    for t in (1.0, 1.02, 1.04):
        hub.accept((r.poll(t), r.message, False), t)
    assert hub.render(1.05, (Motor(), Motor())).right != OFF
    assert hub.render(1.061, (Motor(), Motor())) is None
    hub.accept((r.poll(1.24), r.message, False), 1.24)
    assert not hub.pulses


@pytest.mark.parametrize(
    "name,lang,version,expected",
    [
        ("elden ring", 9, "2.7.2.0", "符合插件版本要求"),
        ("elden ring", 9, "2.6.2.0", "不支持"),
        ("elden ring", 9, "2.7.2.1", "不支持"),
        ("elden ring", 17, "2.7.2.0", "不支持"),
        ("elden ring nightreign", 9, "2.7.2.0", "未确认"),
    ],
)
def test_version_hint_never_claims_that_frames_were_received(
    name, lang, version, expected, monkeypatch
):
    monkeypatch.setattr(elden_build, "_metadata", lambda _: (name, lang, version))
    elden_build._checked.cache_clear()
    result = elden_build._checked("not-opened", 20, 10)
    assert expected in result and "已接收" not in result
    elden_build._checked.cache_clear()
