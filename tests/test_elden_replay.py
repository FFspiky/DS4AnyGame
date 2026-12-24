"""Offline-only fixtures shaped like the public recorders. No game or external software."""

import io
import json
import runpy
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "replay-eldenring.py"
MODULE = runpy.run_path(str(SCRIPT))
analyse = MODULE["analyse"]
HEADER = "timestamp_us,HeroHp,HeroMaxHp,HeroAnimId,NpcId,NpcHp,NpcMaxHp,NpcAnimId\n"


def row(ms=0, anim=100, hp=500, **fields):
    q = [[-1, None, None, None] for _ in range(10)]
    q[7] = [anim, 0.15, 0.15, 0.6]
    return (
        dict(ms=ms, hp=hp, max_hp=500, style=1, left=500, right=110, write=8, read=7, queue=q) | fields
    )


def lines(*rows):
    return io.StringIO("".join(json.dumps(r) + "\n" for r in rows))


def test_siphon_recorder_uses_exact_integers_and_never_promotes_npc_hp_to_player_hit():
    # IDs above 2**24 must not pass through a float32 conversion.
    data = HEADER + (
        "30000000000,500,500,100,1,700,700,221\n"
        "30000033000,500,500,20030500,1,660,700,231\n"
        "30000066000,500,500,20030505,2,550,700,241\n"
        "30000099000,475,500,20030505,2,450,700,241\n"
    )
    s = analyse(io.StringIO(data), "eldengym")
    assert s["mode"] == "replay_only"
    assert s["events"] == {"er_release": 1, "er_hp": 1}
    assert s["counts"]["npc_hp_decrease_unattributed"] == 2
    assert s["counts"]["npc_animation_change"] == 1


@pytest.mark.parametrize(
    "bad",
    [
        "1,1,0,3",
        "2,0,3,4",
        "1,1,2,0",
        "3,400.0,500,20030505",
        "4,0,0",
        "5,4,4.5,600",
        "6,1,1,NaN",
        "7,2,1,252",
        "8,1,2,4,5",
    ],
)
def test_zero_failed_or_noninteger_reads_do_not_link_old_phases(bad):
    data = (
        "timestamp_us,HeroHp,HeroMaxHp,HeroAnimId\n0,500,500,10\n33000,500,500,20030500\n"
        + bad
        + "\n66000,410,500,20030505\n"
    )
    out = analyse(io.StringIO(data), "eldengym")
    assert out["counts"]["rejected"] == 1
    assert not out["events"]


def test_gym_discontinuity_and_csv_header_requirements():
    for head in (
        "hp,max_hp,anim_id",
        "timestamp_us,HeroHp,HeroHp,HeroMaxHp,HeroAnimId",
        "timestamp_us",
    ):
        with pytest.raises(ValueError):
            analyse(io.StringIO(head + "\n"), "eldengym")
    f = io.StringIO(
        "HeroHp,HeroMaxHp,HeroAnimId,timestamp_us\n100,100,30,1000\n"
        "50,100,20030500,500000\n40,100,20030505,500005\n32,100,20030505,400000\n"
    )
    result = analyse(f, "eldengym")
    assert result["counts"]["discontinuities"] == 3
    assert not result["events"]


def test_queue_logs_map_motion_but_have_no_verified_projectile_or_source():
    data = lines(
        row(),
        row(16, 44_036010),
        row(32, 44_036020),
        row(50, 44_036000),
        row(65, 19210),
        row(82, 200, 410),
    )
    s = analyse(data, "er-state")
    assert s["events"] == {"er_shot": 1, "er_block": 1, "er_hp": 1}
    assert s["counts"]["draw_frames"] == s["counts"]["hold_frames"] == 1
    assert "er_arrow" not in s["events"] and "er_hurt" not in s["events"]


@pytest.mark.parametrize(
    "fields",
    [
        {"animError": "unavailable"},
        {"error": "equipment unavailable"},
        {"hp_error": "stale"},
        {"read": 10},
        {"write": -1},
        {"queue": []},
        {"queue": [[1, None, 0, 1]] * 10},
        {"queue": [[7, 1.0, 0.0, float("inf")]] * 10},
        {"style": 4},
        {"style": True},
        {"max_hp": 0},
        {"queue": [[True, 1, 1, 1]] * 10},
        {"hp": 0},
        {"ms": -1},
    ],
)
def test_failed_state_log_resets_without_showing_the_raw_row(fields):
    s = analyse(
        lines(
            row(),
            row(23, 20_030500),
            row(48, **{k: v for k, v in fields.items() if k != "ms"}) | fields,
            row(65, 20_030505, 350),
        ),
        "er-state",
    )
    assert s["counts"]["rejected"] == 1 and not s["events"]
    assert "unavailable" not in str(s)


def test_watcher_is_milestones_only_no_matter_what_the_token_says():
    base = {"ts": "2026-08-15T01:23:45.1234567Z", "token": "parry_verified", "flag": 125}
    r = analyse(lines(base, base | {"flag": 0}, base | {"flag": -1}, {"flag": 42}, None), "watcher")
    assert r["counts"] == dict(rows=5, flag=1, location=1, rejected=3)
    assert not r["events"] and "parry" not in str(r)


def test_cli_reads_only_explicit_input_and_prints_only_counts(tmp_path, monkeypatch, capsys):
    file = tmp_path / "state-test.jsonl"
    file.write_text(lines(row(private="never-echo"), row(23, 20_030505)).getvalue(), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "er-state", str(file)])
    assert MODULE["main"]() == 0
    text = capsys.readouterr().out
    assert all(x not in text for x in ("never-echo", "20030505", "private", str(tmp_path)))
    assert json.loads(text)["events"] == {"er_swing": 1}
    assert list(tmp_path.iterdir()) == [file]


def test_giant_line_is_rejected():
    with pytest.raises(ValueError):
        analyse(io.StringIO("x" * 65537), "er-state")
