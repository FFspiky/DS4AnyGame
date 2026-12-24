"""Recorded-state invariants. These are artificial observations, never in-save validation."""

from dataclasses import replace
from pathlib import Path

import pytest

from dsany.elden_combat import Tracker, wielded
from dsany.elden_stream import Clip, Sample
from dsany.game_signals import Reception, Session, Target
from dsany.generic import Motor
from dsany.protocol import OFF

BASE = Sample(
    0,
    900,
    1000,
    (Clip(),),
    left=331001,
    right=260001,
    left_type=67,
    right_type=7,
    style=1,
    target=22,
    target_hp=800,
    target_max=900,
)
REST = Motor(), Motor()


def names(events):
    return [e["event"] for e in events if e["event"] not in ("reset", "state")]


class Sequence:
    def __init__(self, **fields):
        self.tracker = Tracker()
        self.hub = Session(Target(1245620, "eldenring", Path(), True, observer=True), Reception())
        self.sample = replace(BASE, **fields)
        self.step(delta=0)

    def step(self, ident=0, ms=0, length=410, delta=16, **extra):
        queue = extra.pop("queue", (Clip(ident, ms, length),))
        t = (self.sample.stamp + delta) & 0xFFFFFFFF
        self.sample = replace(self.sample, stamp=t, queue=queue, **extra).validate()
        self.events = self.tracker.observe(self.sample)
        self.hub.accept((self.events, "", False), t / 1000)
        self.fx = self.hub.render(t / 1000, REST)
        self.state = self.hub.state
        return names(self.events)


@pytest.mark.parametrize("style,hands", [(0, (0, 0)), (1, (67, 7)), (2, (67, 67)), (3, (7, 7))])
def test_actual_hand_style_not_inferred_from_icons(style, hands):
    s = Sequence(style=style)
    assert wielded(s.sample) == hands
    assert (s.state["left"], s.state["right"]) == hands
    assert not s.hub.pulses
    s.hub.equipped = {"right": "bow"}
    assert s.hub.render(0, REST).right[0] != 0x22


@pytest.mark.parametrize(
    "start,end",
    [(30500, 30505), (30501, 30505), (30510, 30515), (32500, 32505), (32501, 32505), (32510, 32515)],
)
def test_linked_release_requires_matching_phase(start, end):
    seq = Sequence()
    n = 20_000000 + start
    assert not seq.step(n)
    initial = seq.fx.right
    assert seq.state["phase"] == "charge" and initial != OFF
    seq.step(n, 345)
    assert seq.fx.right != initial and 0.83 < seq.state["progress"] < 0.85
    assert seq.step(20_000000 + end) == ["er_release"]
    assert seq.fx.right == OFF and seq.fx.amplitude_r > seq.fx.amplitude_l
    assert not seq.step(20_000000 + end, 52)
    assert not seq.state["phase"]
    assert "蓄力转重击挥出" in seq.hub.reception.changes
    assert "命中" not in seq.fx.label


def test_mismatched_or_missing_start_does_not_claim_a_charge_or_a_hit():
    s = Sequence()
    assert s.step(20_030505) == ["er_swing"]
    s.step(20_030500, 207, 0)
    assert not s.state["progress"]
    assert s.step(21_030505, delta=80) == ["er_swing"]
    s.step(20_030500, 400)
    assert not s.step(20_030505, delta=120)
    assert s.events[0]["event"] == "reset" and not s.hub.pulses


@pytest.mark.parametrize(
    "group,start,stop",
    [(27, 30500, 30950), (145, 32510, 32955), (147, 32500, 32950), (151, 30510, 30955)],
)
def test_charged_feint_only_on_matched_chain(group, start, stop):
    s = Sequence(right_type=15)
    s.step(group * 1_000_000 + start, 80)
    assert s.step(group * 1_000_000 + stop) == ["er_feint"]
    assert not s.state["phase"] and s.fx.right == OFF
    other = Sequence()
    assert not other.step(group * 1_000_000 + stop)
    other.step(28_030500, 40)
    assert not other.step(28_030950)


def test_interrupt_does_not_resurrect_blending_or_expired_actions():
    s = Sequence()
    s.step(20_030500, 10)
    assert s.step(queue=(Clip(27111), Clip(20_030500, 30, 410))) == ["er_interrupt"]
    assert s.fx.right == OFF
    assert not s.step(20_030500, 60)
    assert not s.state["phase"]
    s.step()
    s.step(20_030500, 14)
    for _ in range(6):
        assert not s.step(20_030500, 14)
    assert not s.state["phase"]
    assert "er_release" not in s.hub.pulses


def test_switch_weapon_or_character_is_not_a_release():
    s = Sequence()
    s.step(20_030500, 104)
    assert not s.step(20_030505, right=960001)
    assert s.events[0]["event"] == "reset"
    assert not s.step(20_030500, 35, player=2, hp=120)
    assert not s.hub.pulses and not s.state["phase"]
    assert not s.step(200, hp=100, max_hp=900)
    assert s.step(hp=0) == ["er_hp"]
    assert s.fx.right == s.fx.left == OFF
    assert not s.step(hp=900)
    assert not s.hub.pulses


@pytest.mark.parametrize(
    "motion,cue",
    [
        (19210, "er_block"),
        (2_019320, "er_block"),
        (10001, "er_block"),
        (10004, "er_just"),
        (19510, "er_break"),
        (20_030700, "er_counter"),
        (20_032700, "er_counter"),
        (20_031270, "er_landing"),
        (20_033270, "er_landing"),
        (20_030000, "er_light"),
    ],
)
def test_guard_and_motion_do_not_invent_outcome(motion, cue):
    s = Sequence()
    assert not s.step(guard=True)
    assert s.state["guard"] and s.fx.left != OFF and not s.fx.amplitude_l
    assert s.step(motion) == [cue]
    assert not s.step(motion, 43)
    assert not s.step(queue=(Clip(motion, 43, 410), Clip(motion, 43, 410)), read=1)
    assert not s.fx.amplitude_l or s.fx.amplitude_l <= 0.78
    assert list(s.hub.reception.changes.values()) == [1]


@pytest.mark.parametrize("group", [692, 693, 695, 696, 697])
def test_parry_attempt_and_reaction_are_separate(group):
    s = Sequence()
    assert s.step(group * 1_000_000 + 40040) == ["er_parry"]
    assert s.step(target_anim=5820) == []
    assert s.step(target_anim=5800) == ["er_deflected"]
    assert not s.step(target_anim=5810)
    assert not s.step(target_anim=0)
    assert not s.step(target_anim=8501)
    assert s.hub.reception.changes == {"盾反起手": 1, "盾反后目标出现被弹开动作": 1}


def test_reaction_requires_same_lock_and_recent_attempt_with_a_shield():
    s = Sequence()
    assert not s.step(target_anim=5800)
    s.step(692_040000)
    assert not s.step(target=30, target_anim=8500)
    assert not s.step(target=22, target_anim=8501)
    s = Sequence()
    s.step(693_040040)
    for _ in range(7):
        assert not s.step(delta=100)
    assert not s.step(target_anim=5800)
    s = Sequence(style=3)
    assert not s.step(692_040000)
    assert not s.step(target_anim=5800)


@pytest.mark.parametrize("group", [44, 45, 51, 231])
def test_bow_pose_shot_and_new_projectile(group):
    s = Sequence(style=3, right_type=51)
    base = group * 1_000_000
    assert not s.step(base + 36010, 15)
    draw = s.fx.right
    assert s.state["phase"] == "draw"
    assert not s.step(base + 36020)
    assert s.state["phase"] == "hold" and s.fx.right != draw
    assert s.step(base + 36000) == ["er_shot"]
    assert s.fx.right == OFF
    assert s.step(arrows=1) == ["er_arrow"]
    assert s.fx.amplitude_r > 0.5 and "er_shot" not in s.hub.pulses
    assert not s.step(arrows=1)
    assert not s.step(arrows=1)


def test_without_arrow_or_matching_group_never_signal_projectile():
    s = Sequence(style=3, right_type=51)
    s.step(44_036010)
    assert s.step(27110) == ["er_lower"]
    assert s.fx.right == OFF and "er_arrow" not in s.hub.pulses
    assert not s.step(20_032200)
    assert not Sequence().step(44_036010)
    assert not Sequence().step(44_036000)
    assert not Sequence().step(402_030500)
    assert not Sequence().step(44_032200)
    direct = Sequence(style=3, right_type=53)
    assert direct.step(44_036000, arrows=1) == ["er_arrow"]


def test_crossbow_and_rapid_arrow_do_not_generate_false_draw_or_double_pulse():
    s = Sequence(style=3, right_type=55)
    assert s.step(46_037040) == ["er_empty"]
    assert s.step(46_037030) == ["er_reload"]
    assert not s.step(46_037010)
    assert s.state["phase"] == ""
    assert s.step(46_037000, arrows=3) == ["er_arrow"]
    assert not s.step(46_037000, arrows=4)
    assert s.step(arrows=5, delta=65) == ["er_arrow"]


def test_owner_change_vs_stale_identity_vs_damage_update():
    s = Sequence()
    assert s.step(target_hp=720) == ["er_loss"]
    assert s.step(target_hp=620, target_source=2, delta=75) == ["er_loss"]
    assert s.step(target_hp=520, target_source=1) == ["er_source"]
    assert s.step(target_hp=495, delta=80) == ["er_loss"]
    assert s.step(target_hp=440, target_damage_id=8, delta=80) == ["er_loss"]
    assert s.step(20_030000) == ["er_light"]
    assert s.step(target_hp=310, target_damage_id=9) == ["er_contact"]
    assert s.step(target_hp=200, target_source=2, delta=100) == ["er_loss"]
    assert not s.step(target_hp=150, target=20, target_source=1)
    assert not s.step(target_hp=110, target_max=500)
    assert not s.step(target_hp=0, target=0, target_max=0)
    assert not s.step(target_hp=20, target=22, target_max=900, target_source=1)


def test_hp_loss_and_damage_evidence_are_distinct_from_outgoing_effects():
    s = Sequence()
    assert s.step(hp=805) == ["er_hp"]
    assert s.step(hp=731, source=41, damage_id=375) == ["er_hurt"]
    assert s.fx.amplitude_l > s.fx.amplitude_r
    assert s.step(hp=691, delta=97) == ["er_hp"]
    assert s.step(hp=612, damage_id=541, delta=105) == ["er_hurt"]
    assert s.step(hp=533, source=42, delta=105) == ["er_hurt"]
    assert not s.step(damage_id=810)
    assert not s.step(hp=530, max_hp=602)


def test_repeated_damage_numbers_are_corroboration_only_on_stable_local_source():
    s = Sequence(target_source=1, target_number=66)
    assert s.step(target_hp=703, target_number=163) == ["er_loss"]
    assert s.step(20_030000) == ["er_light"]
    assert s.step(delta=78, target_hp=600, target_number=266) == ["er_contact"]
    assert s.step(delta=80, target_hp=580, target_number=266) == ["er_loss"]
    assert s.step(delta=80, target_hp=570, target_number=276, target_source=2) == ["er_loss"]
    assert not s.step(target_number=286)
    assert "er_source" not in s.hub.pulses


def test_dead_or_interrupted_charge_never_reintroduces_a_retired_pose():
    s = Sequence()
    s.step(20_030500, 88)
    s.step(20_030505, 0)
    assert not s.state["phase"]
    assert not s.step(queue=(Clip(20_030505, 24, 400), Clip(20_030500, 126, 400)))
    assert not s.state["phase"]


def test_real_fp_and_stamina_can_tap_but_small_continuous_costs_stay_quiet():
    s = Sequence(fp=110, max_fp=115, stamina=104, max_stamina=120)
    assert s.step(fp=103) == ["er_fp"]
    assert s.step(stamina=94) == ["er_stamina"]
    for i in range(93, 50, -1):
        assert not s.step(stamina=i)
    assert s.step(20_030505, stamina=24) == ["er_swing"]


def test_reception_contains_aggregate_labels_only():
    s = Sequence()
    s.step(20_030500, 200)
    s.step(20_030505, target_source=1, target_hp=700)
    report = s.hub.reception.snapshot(1245620)
    assert "重击蓄力阶段" in report["seen"]
    assert set(report) == {"id", "frames", "changes", "seen"}
    assert all(raw not in str(report) for raw in ("20030500", "331001", "260001", "player", "queue"))
