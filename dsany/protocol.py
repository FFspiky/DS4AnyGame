"""DualSense wire formats. Trigger mappings adapted from MIT DualPulse.

See THIRD-PARTY-NOTICES.md and licenses/DualPulse.txt. CRC is the standard
transport checksum. No authentication or cryptographic protection is bypassed.
"""

import math
import struct
import zlib


def clamp(value, low=0, high=255):
    return max(low, min(high, int(value)))


def raw(values):
    if len(values) > 11:
        raise ValueError("trigger data exceeds 11 bytes")
    return bytes(clamp(x) for x in values).ljust(11, b"\0")


OFF = raw([5])


def zoned(values, frequency=0):
    if len(values) != 10:
        raise ValueError("ten trigger zones required")
    mask = packed = 0
    for i, strength in enumerate(values):
        strength = clamp(strength, 0, 8)
        if strength:
            mask |= 1 << i
            packed |= (strength - 1) << (i * 3)
    if not mask:
        return OFF
    b = bytearray(11)
    b[0] = 0x26 if frequency else 0x21
    struct.pack_into("<HI", b, 1, mask, packed)
    b[9] = clamp(frequency)
    return bytes(b)


def feedback(start=1, strength=2):
    start = clamp(start, 0, 9)
    return zoned([0 if i < start else strength for i in range(10)])


def vibration(start=1, strength=2, frequency=20):
    if not frequency:
        return OFF
    return zoned([0 if i < clamp(start, 0, 9) else strength for i in range(10)], frequency)


def pattern(code, start, end, *values):
    mask = (1 << start) | (1 << end)
    return raw([code, mask & 255, mask >> 8, *values])


def weapon(start=3, end=6, strength=3):
    start = clamp(start, 2, 7)
    return (
        pattern(0x25, start, clamp(end, start + 1, 8), clamp(strength, 1, 8) - 1) if strength else OFF
    )


def bow(start=1, end=7, strength=3, snap=3):
    start = clamp(start, 0, 7)
    if not strength or not snap:
        return OFF
    return pattern(
        0x22,
        start,
        clamp(end, start + 1, 8),
        (clamp(strength, 1, 8) - 1) | ((clamp(snap, 1, 8) - 1) << 3),
    )


def dsx_trigger(mode, args):
    """Public Legacy UDP trigger modes 0..26. Reject missing/invalid values."""
    if any(
        isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in args
    ):
        raise ValueError("invalid trigger parameter")
    a = [int(x) for x in args]
    presets = {
        1: [2, 144, 160, 255],
        2: [2, 128, 160, 255],
        3: [2, 69, 160, 255],
        4: [2, 32, 160, 255],
        5: [2, 16, 160, 255],
        6: [2, 0, 255, 255],
        7: [2, 0, 255, 0],
        9: [33, 2, 39, 33, 0, 39, 38, 2],
        10: [34, 35, 1, 6, 6, 1, 33, 1],
        11: [39, 37, 35, 6, 39, 33, 35, 34],
    }
    if mode in (0, 20):
        return OFF
    if mode in presets:
        return raw(presets[mode])
    minimum = {
        8: 1,
        12: 1,
        13: 2,
        14: 4,
        15: 5,
        16: 3,
        17: 3,
        18: 6,
        19: 0,
        21: 2,
        22: 3,
        23: 3,
        24: 4,
        25: 10,
        26: 11,
    }
    if mode not in minimum or len(a) < minimum[mode]:
        raise ValueError("unknown trigger mode or missing parameters")
    if mode in (8, 19):
        return raw([0x26, 0, 255, 0, 0, 0, 255, clamp(a[0] if mode == 8 else 10)])
    if mode == 12:
        modes = [0, 1, 33, 5, 37, 2, 34, 6, 38, 6, 38, 6, 38, 39, 39, 39, 39]
        if not 0 <= a[0] < len(modes):
            raise ValueError("unknown custom submode")
        return raw([modes[a[0]], *a[1:8]])
    if mode in (13, 21):
        return feedback(a[0], a[1])
    if mode == 14:
        return bow(*a[:4])
    if mode in (16, 22):
        return weapon(*a[:3])
    if mode in (17, 23):
        return vibration(*a[:3])
    if mode == 15:
        start, foot = clamp(a[0], 0, 8), clamp(a[2], 0, 6)
        return (
            pattern(
                0x23,
                start,
                clamp(a[1], start + 1, 9),
                clamp(a[3], foot + 1, 7) | (foot << 3),
                clamp(a[4]),
            )
            if a[4]
            else OFF
        )
    if mode == 18:
        start = clamp(a[0], 0, 8)
        return (
            pattern(
                0x27,
                start,
                clamp(a[1], start + 1, 9),
                clamp(a[2], 0, 7) | (clamp(a[3], 0, 7) << 3),
                clamp(a[4]),
                clamp(a[5]),
            )
            if a[4]
            else OFF
        )
    if mode == 24:
        start = clamp(a[0], 0, 8)
        end = clamp(a[1], start + 1, 9)
        return zoned(
            [
                0
                if i < start
                else round(a[2] + (a[3] - a[2]) * min(i - start, end - start) / (end - start))
                for i in range(10)
            ]
        )
    if mode == 25:
        return zoned(a[:10])
    return zoned(a[1:11], clamp(a[0], 1, 255))


def scale_trigger(data, amount):
    """Attenuate known force fields without moving the detent or changing rate."""
    if amount <= 0 or data == OFF:
        return OFF
    if amount >= 1:
        return data

    def lower(n):
        return max(1, round((n + 1) * amount)) - 1

    b = bytearray(data)
    if b[0] in (0x21, 0x26):
        mask, packed = struct.unpack_from("<HI", b, 1)
        scaled = sum(lower((packed >> (3 * i)) & 7) << (3 * i) for i in range(10) if mask & (1 << i))
        struct.pack_into("<I", b, 3, scaled)
    elif b[0] == 0x25:
        b[3] = lower(b[3] & 7)
    elif b[0] in (0x22, 0x27):
        b[3] = lower(b[3] & 7) | (lower((b[3] >> 3) & 7) << 3)
    elif b[0] in (0x01, 0x06):
        # Simple vibration keeps its frequency in byte 1 and amplitude in byte 2.
        b[2] = round(b[2] * amount)
    elif b[0] == 2:
        b[3] = round(b[3] * amount)
    # Unknown raw DSX effects are left intact, except for the global off switch.
    return bytes(b)


def checksum(report, seed=0xA2):
    struct.pack_into("<I", report, len(report) - 4, zlib.crc32(bytes([seed]) + report[:-4]))
    return bytes(report)


def keepalive_report(sequence=0):
    """BT empty control frame. The two write-enable masks stay clear.

    A heartbeat is never a button press, rumble, light change or trigger reset.
    A host like Steam can still explicitly power off a connected controller.
    """
    report = bytearray(78)
    report[:3] = bytes((0x31, (sequence & 15) << 4, 0x10))
    return checksum(report)


def control_report(
    left=OFF,
    right=OFF,
    color=(85, 190, 160),
    sequence=0,
    bluetooth=True,
    legacy_rumble=None,
    mic=0,
    leds=4,
):
    b = bytearray(78 if bluetooth else 64)
    if bluetooth:
        b[0:3] = bytes([0x31, (sequence & 15) << 4, 0x10])
        o = 3
    else:
        b[0] = 2
        o = 1
    b[o] = 0x0C
    b[o + 1] = 0x77  # LEDs, low-pass, power reset, motor-power reset; no audio path change.
    b[o + 38] = 3
    if not bluetooth and legacy_rumble is not None:
        b[o] |= 3
        b[o + 2] = clamp(legacy_rumble[1])
        b[o + 3] = clamp(legacy_rumble[0])
    b[o + 8] = clamp(mic, 0, 2)
    b[o + 10 : o + 21] = right
    b[o + 21 : o + 32] = left
    b[o + 41] = 2
    b[o + 43] = 0x20 | (leds & 31)
    b[o + 44 : o + 47] = bytes(clamp(c) for c in color)
    return checksum(b) if bluetooth else bytes(b)


def haptics_report(samples, sequence=0, counter=0):
    """32 signed 8-bit stereo frames, 3kHz. Shared physical HID writer only."""
    if len(samples) != 64:
        raise ValueError("expected 64 interleaved samples")
    b = bytearray(142)
    b[:13] = bytes(
        [0x32, (sequence & 15) << 4, 0x91, 7, 0xFE, 0, 0, 0, 0, 0x20, counter & 255, 0x92, 64]
    )
    b[13:77] = bytes(clamp(x, -127, 127) & 255 for x in samples)
    return checksum(b)


def parse_input(report):
    b = bytes(report)
    if b[0:1] == b"\x31" and len(b) >= 78:
        if zlib.crc32(b"\xa1" + b[:-4]) != struct.unpack_from("<I", b, len(b) - 4)[0]:
            raise ValueError("input checksum mismatch")
        d = b[2:]
    elif b[0:1] == b"\x01" and len(b) >= 64:
        d = b[1:]
    else:
        raise ValueError("incomplete controller report")
    t = d[32:36]
    battery_state = d[52] >> 4
    battery = (
        100
        if battery_state == 2
        else min(100, (d[52] & 15) * 10 + 5)
        if battery_state in (0, 1)
        else None
    )
    return {
        "lx": d[0],
        "ly": d[1],
        "rx": d[2],
        "ry": d[3],
        "l2": d[4],
        "r2": d[5],
        "b0": d[7],
        "b1": d[8],
        "b2": d[9],
        "gyro": struct.unpack_from("<hhh", d, 15),
        "accel": struct.unpack_from("<hhh", d, 21),
        "battery": battery,
        "charging": battery_state == 1,
        "touch": {
            "active": not bool(t[0] & 128),
            "x": t[1] | ((t[2] & 15) << 8),
            "y": (t[2] >> 4) | (t[3] << 4),
        },
    }
