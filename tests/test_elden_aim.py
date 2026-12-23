"""Artificial gauges, no screenshots, fonts or game assets in the tests."""

from types import SimpleNamespace

import numpy as np
import pytest

from dsany import elden_aim as aim
from dsany.hud import PLANS, Reader
from dsany.window_read import scale_bounds


def _image(left=7, right=52):
    # Geometric test strokes are deliberately brighter and wider than the HUD.
    y, x = np.ogrid[:132, :164]
    diag = abs(abs(x - 82) - abs(y - 66)) <= 1
    full = np.zeros((132, 164, 3), np.uint8)
    full[diag] = [200, 192, 167]
    slots = np.full((54, 84, 3), 35, dtype=np.uint8)
    for off, end, value in [(8, 37, left), (45, 76, right)]:
        slots[8, off : off + 28] = 98
        if value is None:
            continue
        for i, numeral in enumerate(reversed(str(value))):
            stroke = aim._digits()[int(numeral), 1]
            cell = (15 + 190 * stroke / stroke.max()).astype(np.uint8)
            bound = end - 10 * i
            slots[33:46, bound - 9 : bound] = cell[:, :, None]
    return [full[1:46], full[86:131], slots]


@pytest.mark.parametrize("number", [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 27, 59, 98, 99])
def test_clean_digit_cells_and_two_slots(number):
    assert aim.observe(_image(number, 55)) == (number, 55)
    assert aim.observe(_image(None, number)) == (-1, number)


def test_no_reticle_or_unstable_boxes_do_not_qualify():
    for arr in [0, 1]:
        crops = _image()
        crops[arr][:, :80] = 0
        assert aim.observe(crops) is None
    crops = _image()
    crops[2][6:10] = 32
    assert aim.observe(crops) is None
    crops = _image()
    crops[2][33:46, 28:37] = 220
    assert aim.observe(crops) == (None, 52)
    rng = np.random.default_rng(81)
    for _ in range(40):
        noise = [rng.integers(0, 256, size=im.shape, dtype=np.uint8) for im in crops]
        assert aim.observe(noise) is None


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080), (3840, 2160)])
def test_only_small_strips_are_sampled(size):
    boxes = PLANS["eldenring"][1]
    assert boxes[1:] == aim.BOXES
    total = sum(w * h for _, _, w, h in (scale_bounds(b, size) for b in boxes))
    assert total < 0.05 * size[0] * size[1]


def test_digits_without_player_bars_are_independent_of_weapon_recognition():
    r = Reader("eldenring")
    r.configure(r"C:\Games\Elden")
    empty = np.zeros((56, 801, 3), dtype=np.uint8)
    slots = [(7, 52), (7, 52), (7, 51), (7, 51), (7, 51), (6, 51), (6, 51)]
    data = iter([[empty, *_image(*counts)] for counts in slots] + [None])
    r.screen = SimpleNamespace(read=lambda *_: next(data))
    assert r.poll(1.0) == []
    active = r.poll(1.05)
    assert active == [dict(event="state", game="eldenring", reticle=True)]
    assert r.message.endswith("7 / 52")
    assert r.poll(1.10) == active
    assert r.message.endswith("— / —")
    assert r.poll(1.15) == active + [dict(event="ammo_2", game="eldenring")]
    assert r.poll(1.20) == r.poll(1.25) == active
    assert r.poll(1.30) == active + [dict(event="ammo_1", game="eldenring")]
    assert not r.icons
    assert r.poll(1.35) == [dict(event="reset", game="eldenring")]


@pytest.mark.parametrize(
    "before,after",
    [
        ((7, 52), (7, 52)),
        ((7, 52), (7, 50)),
        ((7, 52), (6, 51)),
        ((7, 52), (7, 53)),
        ((7, 52), (None, 51)),
        ((7, 52), (6, None)),
        ((7, -1), (7, 8)),
        ((0, 9), (-1, 9)),
        ((0, 10), (10, 0)),
        ((None, 8), (None, 7)),
    ],
)
def test_no_replay_for_refill_unknown_multi_slot_swap_or_disappearance(before, after):
    track = aim.Tracker()
    for i, pair in enumerate((before, before, before, after, after, after)):
        assert not track.update(pair, i / 20)[1]


def test_lost_window_stall_and_single_bad_frame_clear_ammo_evidence():
    for gap in (None, 0.3, 0.0):
        track = aim.Tracker()
        f, s = (11, 30), (10, 30)
        for number, t in ((f, 0), (f, 0.05), (s, 0.10), (f, 0.15), (f, 0.2)):
            assert not track.update(number, t)[1]
        if gap is None:
            track.update(None, 0.25)
        at = 0.2 + (gap if gap is not None else 0.10)
        assert not track.update(s, at)[1] and not track.update(s, at + 0.05)[1]


@pytest.mark.parametrize("shift", [0, 1, 2])
def test_short_baseline_two_and_curved_three_are_distinct(shift):
    for index, expected in ((2, 2), (3, 3), (10, 2)):
        stroke = aim._digits()[index, shift]
        for strength in (142, 185, 216):
            patch = np.clip(stroke / stroke.max() * strength + 20, 0, 255)
            assert aim._digit(patch) == expected
    # Two competing interpretations of equal strength must remain unknown.
    combined = np.maximum(aim._digits()[10, shift], aim._digits()[3, shift])
    assert aim._digit(combined / combined.max() * 180 + 20) is None
