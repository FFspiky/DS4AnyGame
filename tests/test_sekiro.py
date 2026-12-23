"""Offline animation records, strict freshness and isolation from the window fallback."""

import struct
from pathlib import PureWindowsPath
from types import SimpleNamespace

import pytest

from dsany import sekiro
from dsany.game_signals import Reception, Session, Target
from dsany.generic import Motor
from dsany.protocol import OFF
from dsany.sekiro import FILENAME, HEADER, Log, Reader, Tracker, decode

EPOCH = 1800000000.0


def row(at, *items, actor="0xabcdef", who="wolf", hp=100, post=100, epoch=None, head=3):
    data = bytearray(288)
    struct.pack_into("<i", data, 232, head)
    for i, item in enumerate(items):
        fields = (item, 0.0, 0.0167) if isinstance(item, int) else item
        struct.pack_into("<iff", data, 32 + 20 * i, *fields)
    return (
        f"{at:.4f},{EPOCH + at if epoch is None else epoch:.4f},{who},{actor},,,,,"
        f"{hp},100,{post},100,1.000,2.000,3.000,{data.hex()}\r\n"
    ).encode()


def frame(*args, **kwargs):
    return decode(row(*args, **kwargs).rstrip(b"\n"))


def append(path, data):
    with path.open("ab") as f:
        f.write(data)


@pytest.fixture
def source(tmp_path, monkeypatch):
    wall = SimpleNamespace(now=0.0)
    monkeypatch.setattr(sekiro, "time", SimpleNamespace(time=lambda: EPOCH + wall.now))
    path = tmp_path / FILENAME
    path.write_bytes(HEADER + b"\r\n")
    return path, wall


@pytest.mark.parametrize(
    "anim,kind",
    [
        (50130101, "wolf_deflect"),
        (50130202, "wolf_deflect"),
        (50130000, "wolf_deflect"),
        (50139910, "wolf_deflect"),
        (50190501, "wolf_deflect"),
        (50120105, "wolf_guard"),
        (50120202, "wolf_guard"),
        (50120000, "wolf_guard"),
        (190000, "wolf_break"),
        (50190100, "wolf_break"),
        (50190150, "wolf_break"),
        (243510000, "wolf_deathblow"),
        (242510100, "wolf_deathblow"),
        (228511700, "wolf_deathblow"),
        (221511800, "wolf_mikiri"),
        (50203000, None),
        (299060, None),
        (50130300, None),
        (50140000, None),
        (50150000, None),
        (100400, None),
        (242510110, None),
        (227500000, None),
        (50308910, None),
        (99999999, None),
    ],
)
def test_only_new_player_actions_not_inputs_ambiguous_hits_or_animation_tails(anim, kind):
    tracker = Tracker()
    assert tracker.observe(frame(1.0, 100)) is None
    assert tracker.observe(frame(1.02, anim, 299060, post=0)) == kind
    assert tracker.observe(frame(1.04, 299060, anim, post=0)) is None
    assert tracker.observe(frame(1.06, (anim, 0.04, 0.06))) is None


def test_repeat_deflect_hidden_by_blend_and_same_id_restart():
    tracker = Tracker()
    assert tracker.observe(frame(1.0, 50130101)) is None
    assert tracker.observe(frame(1.02, 50130101)) is None
    assert tracker.observe(frame(1.08, 50130101, 50130101, 299060)) == "wolf_deflect"
    assert tracker.observe(frame(1.09, 50130102)) is None
    assert tracker.observe(frame(1.15, 50130101, 50120105)) is None
    assert tracker.observe(frame(1.21, 50120105, 50190100, post=100)) == "wolf_break"


def test_lightning_requires_catch_then_swing_within_two_seconds():
    tracker = Tracker()
    assert tracker.observe(frame(1)) is None
    assert tracker.observe(frame(1.04, 102930)) is None
    assert tracker.observe(frame(1.08, 50308910)) == "wolf_lightning"
    assert tracker.observe(frame(1.14, 50308900)) is None
    assert tracker.observe(frame(1.21, 102900)) is None
    for step in range(1, 36):
        assert tracker.observe(frame(1.21 + step * 0.06)) is None
    assert tracker.observe(frame(3.37, 50308900)) is None


@pytest.mark.parametrize("animation,kind", [(50120105, "wolf_guard"), (190000, "wolf_break")])
def test_preceding_chip_loss_and_following_loss_do_not_mask_guard(animation, kind):
    tracker = Tracker()
    assert tracker.observe(frame(1.0)) is None
    assert tracker.observe(frame(1.0167, hp=95)) is None
    assert tracker.observe(frame(1.0333, animation, hp=95)) == kind
    assert tracker.observe(frame(1.05, animation, hp=91)) is None
    assert tracker.observe(frame(1.1, hp=91)) is None
    assert tracker.observe(frame(1.14, hp=89)) is None
    assert tracker.observe(frame(1.20, hp=89)) == "damage"


def test_hp_is_independent_of_posture_and_player_identity():
    tracker = Tracker()
    assert tracker.observe(frame(1, hp=86)) is None
    assert tracker.observe(frame(1.01, hp=70, post=0)) is None
    assert tracker.observe(frame(1.02, hp=80, post=100)) is None
    assert tracker.observe(frame(1.06, hp=80, post=100)) == "damage"
    assert tracker.observe(frame(1.08, 50130101, actor="0x341", hp=40)) is None
    assert tracker.observe(frame(1.21, 50130102, actor="0x341")) is None
    assert tracker.observe(frame(1.22, 50120105, actor="0x341", epoch=EPOCH + 1.30)) is None


@pytest.mark.parametrize(
    "data",
    [
        b"junk",
        b"x" * 1025,
        row(1)[:-24],
        row(1, head=10),
        row(1, actor="0x0"),
        row(1, who="player"),
        row(1, hp=0),
        row(1, post=101),
        row(1, epoch=float("nan")),
        row(1, (50130101, 0.0, float("nan"))),
        row(1).replace(b"1800000001.0000", b""),
        row(1).replace(b"0xabcdef", b"0xabcdef,0"),
        row(1).replace(b",,,,,", b",4,,,,"),
    ],
)
def test_malformed_or_dead(data):
    with pytest.raises(ValueError):
        decode(data.rstrip(b"\n"))


def test_file_tail_only_real_time_nondecreasing_complete_wolf_rows(source):
    path, wall = source
    log = Log(path)
    append(path, row(0, 50130101))
    assert log.poll(0) == []
    append(path, row(0.01) + row(0.02, 50120105, who="boss") + row(0.03, 50130102)[:-2])
    wall.now = 0.04
    assert [e["event"] for e in log.poll(0.04)] == ["state"]
    assert log.poll(0.045) == []
    append(path, b"\r\n" + row(0.04, 50130102))
    wall.now = 0.05
    assert [e["event"] for e in log.poll(0.05)] == ["state", "wolf_deflect"]
    append(path, row(0.03, 50120105))
    assert log.poll(0.055) == []
    assert log.poll(0.4) == [] and not log.expires
    append(path, row(0.39, 50120105))
    wall.now = 0.4
    assert [e["event"] for e in log.poll(0.4)] == ["state"]


def test_stale_wrong_source_and_truncation_never_replay(source):
    path, wall = source
    log = Log(path)
    assert log.poll(0) == []
    append(path, row(0.01) + row(0.03, 50120101))
    wall.now = 0.9
    assert log.poll(0.9) == [] and "延迟" in log.message
    append(path, row(0.91, 50120105) + row(2, 50130101))
    assert log.poll(0.91) == []
    path.write_bytes(HEADER + b"\n" + row(0.91, 50130101))
    wall.now = 0.94
    assert log.poll(0.94) == []
    append(path, row(0.95, 50130101))
    wall.now = 0.96
    assert [e["event"] for e in log.poll(0.96)] == ["state"]
    path.write_bytes(b"t_perf,raw\n" + row(0.97, 50120102))
    assert log.poll(0.97) == [] and not log.expires
    path.unlink()
    assert log.poll(0.98) == []
    path.write_bytes(HEADER + b"\n" + row(0.99))
    assert log.poll(0.99) == []
    append(path, row(1, 50120101) * 150)
    assert log.poll(1) == []


def test_inactive_or_incomplete_source_resets_after_prior_events(source):
    path, wall = source
    log = Log(path)
    assert log.poll(0) == []
    append(path, row(0.01) + row(0.04, 50120101) + row(0.05, hp=0))
    wall.now = 0.055
    assert log.poll(0.055) == []
    append(path, row(0.06, 50130101) + row(0.07, 50130101))
    wall.now = 0.08
    assert [e["event"] for e in log.poll(0.08)] == ["state"]
    append(path, b"x" * 1048)
    assert log.poll(0.1) == [] and not log.expires


def test_delayed_group_keeps_only_latest_cue(source):
    path, wall = source
    log = Log(path)
    assert log.poll(0) == []
    append(path, row(0.01) + row(0.04, 50120105) + row(0.10, 50130102))
    wall.now = 0.11
    assert [e["event"] for e in log.poll(0.11)] == ["state", "wolf_deflect"]


def test_refuses_reparse_files_before_open(source, monkeypatch):
    path, wall = source
    log = Log(path)
    monkeypatch.setattr(sekiro, "_link", lambda value: True)
    assert log.poll(wall.now) == []
    assert "不可读" in log.message


def test_foreground_loss_resets_latest_file_position_and_hud_is_optional(source, monkeypatch):
    path, wall = source
    front = SimpleNamespace(active=True)
    expected = PureWindowsPath("C:/Games/Example/sekiro.exe")

    def check(game):
        assert game == expected
        return front.active

    monkeypatch.setattr(sekiro, "WindowReader", lambda: SimpleNamespace(foreground=check))
    monkeypatch.setattr(sekiro.hud, "Reader", lambda *_: pytest.fail("CSV must not enable capture"))
    reader = Reader(path, False)
    reader.configure(expected.parent)
    assert not reader.poll(0)
    append(path, row(0.01) + row(0.04, 50120101))
    wall.now = 0.05
    assert [e["event"] for e in reader.poll(0.05)] == ["reset", "state", "wolf_guard"]
    front.active = False
    assert reader.poll(0.06) == [dict(game="sekiro", event="reset")]
    append(path, row(0.07, 50130101))
    front.active = True
    wall.now = 0.08
    assert not reader.poll(0.08)
    append(path, row(0.09, 50130102))
    wall.now = 0.1
    assert [e["event"] for e in reader.poll(0.1)] == ["reset", "state"]


def test_csv_priority_then_consented_hud_without_old_action(source, monkeypatch):
    path, wall = source
    reader = Reader(path, True)
    reader.configure(path.parent)
    reader.screen = SimpleNamespace(foreground=lambda *_: True)
    calls = []

    class HUD:
        def __init__(self, tag):
            assert tag == "sekiro"

        def configure(self, root):
            calls.append("fresh")

        def poll(self, now):
            self.message = "状态栏"
            calls.append(now)
            return [dict(game="sekiro", event="state")]

    monkeypatch.setattr(sekiro.hud, "Reader", HUD)
    assert reader.poll(0.01) == [dict(game="sekiro", event="state")]
    append(path, row(0.02) + row(0.04, 50130102))
    wall.now = 0.05
    assert reader.poll(0.05)[-1]["event"] == "wolf_deflect"
    assert reader.poll(0.15) == [] and calls == ["fresh", 0.01]
    assert [e["event"] for e in reader.poll(0.31)] == ["reset", "state"]
    assert calls == ["fresh", 0.01, "fresh", 0.31]


@pytest.mark.parametrize("name", sorted(sekiro.ACTIONS))
def test_session_source_mapping_and_no_latched_triggers(name, tmp_path):
    receipt = Reception()
    t = Target(814380, "sekiro", tmp_path, True, combat_log=tmp_path / FILENAME, allow_hud=False)
    session = Session(t, receipt)
    motors = (Motor(), Motor())
    event = {"event": name, "game": "sekiro"}
    session.accept(([dict(game="sekiro", event="state"), event], "", False), 0)
    assert session.render(0, motors) is None
    session.accept(([dict(game="sekiro", event="state", fight_log=True), event], "", False), 0.1)
    fx = session.render(0.1, motors)
    assert fx.source == "sekiro" and fx.left == fx.right == OFF
    assert fx.amplitude_l > 0 and fx.amplitude_r > 0
    assert list(receipt.changes) == [fx.label]
    assert "玩家动作" in session.status(0.1)["source"]
    assert session.render(0.36, motors) is None
    assert session.render(0.5, motors) is None


def test_offline_count_only_cli_does_not_allow_relative_time_in_live_parser(tmp_path):
    import gzip
    import runpy
    from pathlib import Path

    audit = runpy.run_path(str(Path(__file__).parents[1] / "scripts/verify-sekiro-log.py"))["audit"]
    f = tmp_path / "historical.csv.gz"
    lines = [row(0.01), row(0.03, 50130101), row(0.05, 50130101), row(0.07, 50120102)]
    clean = [b",".join([line.split(b",", 2)[0], b"", line.split(b",", 2)[2]]) for line in lines]
    f.write_bytes(gzip.compress(HEADER + b"\r\n" + b"".join(clean)))
    assert not audit(f)["events"]
    assert audit(f, relative=True)["events"] == {"wolf_deflect": 1, "wolf_guard": 1}
    assert audit(f, relative=True)["rows_using_relative_clock"] == 4
    assert "0xabcdef" not in str(audit(f, relative=True))
    with pytest.raises(ValueError):
        decode(clean[0].rstrip())
    f.write_bytes(gzip.compress(HEADER + b"\r\n" + lines[0][:-4]))
    with pytest.raises(ValueError):
        audit(f)
