import zlib
from types import SimpleNamespace

import pytest

from dsany.device import DeviceWorker
from dsany.protocol import (
    OFF,
    bow,
    checksum,
    control_report,
    dsx_trigger,
    feedback,
    haptics_report,
    parse_input,
    vibration,
    weapon,
)


def test_known_trigger_vectors():
    assert feedback(0, 1) == bytes.fromhex("21ff030000000000000000")
    assert weapon(3, 6, 3) == bytes.fromhex("2548000200000000000000")
    assert bow(1, 7, 3, 3) == bytes.fromhex("2282001200000000000000")
    assert feedback(0, 0) == OFF
    assert vibration(2, 2, 0) == OFF


def test_control_transport_offsets_and_integrity():
    left_signal = feedback(0, 1)
    right_signal = weapon(3, 6, 3)
    bt = control_report(left_signal, right_signal, sequence=3)
    assert len(bt) == 78 and bt[:4] == b"\x31\x30\x10\x0c"
    assert bt[13:24] == right_signal and bt[24:35] == left_signal
    assert not (bt[3] & 3)  # Do not select legacy motors while streaming haptics.
    assert int.from_bytes(bt[-4:], "little") == zlib.crc32(b"\xa2" + bt[:-4])
    usb = control_report(left_signal, right_signal, bluetooth=False)
    assert usb[11:22] == right_signal and usb[22:33] == left_signal


def test_haptic_channels_do_not_cross():
    samples = [v for _ in range(32) for v in (42, -17)]
    report = haptics_report(samples, 7, 21)
    assert len(report) == 142 and report[0:2] == b"\x32\x70"
    assert report[9] == 0x20  # Nonzero controller playback buffer; zero suppresses haptics.
    assert report[10] == 21 and report[11:13] == b"\x92\x40"
    assert report[13:77] == bytes([42, 239]) * 32
    with pytest.raises(ValueError):
        haptics_report([0] * 63)


def test_input_wire_layout_and_corruption_detection():
    report = bytearray(78)
    report[0] = 49
    report[2:8] = bytes([1, 127, 255, 128, 45, 230])
    report[9] = 0x28
    report[54] = 8
    checksum(report, 0xA1)
    state = parse_input(report)
    assert (state["lx"], state["r2"], state["b0"], state["battery"]) == (1, 230, 0x28, 85)
    report[7] ^= 1
    with pytest.raises(ValueError):
        parse_input(report)


def test_bad_bt_input_cannot_latch_a_trigger_or_hide_the_next_release():
    def packet(r2):
        report = bytearray(78)
        report[0] = 0x31
        report[7] = r2
        return checksum(report, 0xA1)

    bad = bytearray(packet(255))
    bad[7] ^= 1
    # Empty reads separate polls. No physical device or output thread is opened.
    reports = iter([packet(72), bad, b"\x31", b"", bad, b"", bad, packet(0), b""])
    observed = []
    worker = DeviceWorker(None)
    worker.handle = SimpleNamespace(read=lambda size, timeout_ms: next(reports))
    worker.monitor = SimpleNamespace(observe=lambda state, now: observed.append(state["r2"]))
    assert worker._read(0) == 1
    assert worker.status["input"]["r2"] == 72
    assert worker._read(0.003) == 0
    assert worker.status["input"]["r2"] == 72
    assert worker._read(0.006) == 1
    assert worker.status["input"]["r2"] == 0
    assert worker.status["invalid_reports"] == 4
    assert observed == [72, 0]


@pytest.mark.parametrize(
    "mode,args",
    [
        (0, []),
        (1, []),
        (2, []),
        (3, []),
        (4, []),
        (5, []),
        (6, []),
        (7, []),
        (8, [20]),
        (9, []),
        (10, []),
        (11, []),
        (12, [2, 1, 2, 3]),
        (13, [0, 3]),
        (14, [0, 7, 3, 3]),
        (15, [1, 8, 1, 5, 12]),
        (16, [3, 6, 3]),
        (17, [2, 3, 20]),
        (18, [1, 8, 2, 4, 20, 5]),
        (19, []),
        (20, []),
        (21, [1, 3]),
        (22, [3, 6, 3]),
        (23, [2, 3, 20]),
        (24, [1, 8, 2, 5]),
        (25, [2] * 10),
        (26, [20] + [2] * 10),
    ],
)
def test_dsx_mode_coverage(mode, args):
    assert len(dsx_trigger(mode, args)) == 11


def test_dsx_rejects_invalid_parameters():
    for mode, args in [(27, []), (14, [0]), (12, [999]), (13, [0, float("nan")])]:
        with pytest.raises(ValueError):
            dsx_trigger(mode, args)
