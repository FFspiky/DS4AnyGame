"""Small read-only, session-local transport for the opt-in ER observer.

The producer is a resident offline mod. Never open the game for memory access,
create a mapping, send commands, accept a path or connect to a network service.
"""

import ctypes as c
import os
import struct
from ctypes import wintypes as wt
from dataclasses import dataclass

from .window_read import _bind

SLOTS = 16
RECORD = struct.Struct("<64I")
HEADER = struct.Struct("<4sI")
SIZE = HEADER.size + SLOTS * RECORD.size
MAX_AGE = 110
MASK = 0xFFFFFFFF
FILE_MAP_READ = 4


@dataclass(frozen=True, slots=True)
class Clip:
    id: int = 0
    ms: int = 0
    length: int = 0


@dataclass(frozen=True, slots=True)
class Sample:
    stamp: int
    hp: int
    max_hp: int
    queue: tuple[Clip, ...]
    read: int = 0
    player: int = 1
    fp: int = 0
    max_fp: int = 0
    stamina: int = 0
    max_stamina: int = 0
    left: int = 0
    right: int = 0
    left_type: int = 0
    right_type: int = 0
    style: int = 0
    guard: bool = False
    guard_right: bool = False
    damage_id: int = 0
    source: int = 0
    target: int = 0
    target_hp: int = 0
    target_max: int = 0
    target_source: int = 0
    target_damage_id: int = 0
    target_anim: int = 0
    arrows: int = 0
    attack_right: bool = True
    damage_level: int = 0
    target_level: int = 0
    target_number: int = 0

    def validate(self):
        good = (
            self.player > 0
            and 0 <= self.hp <= self.max_hp <= 1_000_000
            and self.max_hp > 0
            and 0 <= self.fp <= 1_000_000
            and 0 <= self.max_fp <= 1_000_000
            and 0 <= self.stamina <= 1_000_000
            and 0 <= self.max_stamina <= 1_000_000
            and 0 <= self.left <= 0x7FFFFFFF
            and 0 <= self.right <= 0x7FFFFFFF
            and 0 <= self.left_type <= 65535
            and 0 <= self.right_type <= 65535
            and self.style in range(4)
            and self.target_source in (0, 1, 2)
            and 0 <= self.target_hp <= self.target_max <= 0x7FFFFFFF
            and bool(self.target) == bool(self.target_max)
            and 0 <= self.target_anim <= 0x7FFFFFFF
            and 0 <= self.target_number <= 0x7FFFFFFF
            and 0 <= self.read < len(self.queue) <= 10
            and all(
                0 <= a.id <= 0x7FFFFFFF and 0 <= a.ms <= 3600000 and 0 <= a.length <= 3600000
                for a in self.queue
            )
        )
        if not good:
            raise ValueError("invalid offline combat sample")
        return self


def _decode(w):
    if w[3] != 1:
        if w[3] not in (2, 3, 4, 5) or any(w[4:63]):
            raise ValueError("unknown or nonempty inactive frame")
        return w[3]
    if w[16] > 3 or w[27] >= 10 or w[58] > 1 or max(w[59:61]) > 255:
        raise ValueError("invalid flags or queue")
    return Sample(
        stamp=w[1],
        player=w[4],
        hp=w[5],
        max_hp=w[6],
        fp=w[7],
        max_fp=w[8],
        stamina=w[9],
        max_stamina=w[10],
        left=w[11],
        right=w[12],
        left_type=w[13],
        right_type=w[14],
        style=w[15],
        guard=bool(w[16] & 1),
        guard_right=bool(w[16] & 2),
        damage_id=w[17],
        source=w[18],
        target=w[19],
        target_hp=w[20],
        target_max=w[21],
        target_source=w[22],
        target_damage_id=w[23],
        target_anim=w[24],
        arrows=w[25],
        read=w[26],
        queue=tuple(Clip(*w[i : i + 3]) for i in range(28, 58, 3)),
        attack_right=bool(w[58]),
        damage_level=w[59],
        target_level=w[60],
        target_number=w[62],
    ).validate()


@dataclass(frozen=True, slots=True)
class Batch:
    head: int
    age: int
    discontinuity: bool
    samples: tuple[Sample | int, ...]


def decode(data, pid, now, previous=0):
    """Consume only recent contiguous records. A gap restarts at the newest baseline."""
    if len(data) != SIZE or not 0 < pid <= MASK:
        raise ValueError("invalid observer channel")
    magic, head = HEADER.unpack_from(data)
    if magic != b"DER1" or not head:
        raise ValueError("unsupported or unpublished channel")
    # Sequence zero is reserved. Treat wrap as a boundary so the first
    # post-wrap slot can never alias an unread pre-wrap record.
    gap = not previous or head < previous or head - previous > SLOTS
    samples = []
    last_tick = None
    for n in range(head if gap or previous == head else previous + 1, head + 1):
        w = RECORD.unpack_from(data, HEADER.size + (n % SLOTS) * RECORD.size)
        if w[0] != n or w[-1] != n or w[2] != pid:
            raise ValueError("torn or foreign observer record")
        age = (now - w[1]) & MASK
        if age > MAX_AGE:
            if n == head:
                raise ValueError("stale or future observer record")
            gap = True
            samples.clear()
            continue
        if last_tick is not None and ((w[1] - last_tick) & MASK) > MAX_AGE:
            raise ValueError("invalid observer clock")
        last_tick = w[1]
        if previous != head:
            samples.append(_decode(w))
    return Batch(head, age, gap, tuple(samples[-1:] if gap else samples))


class Channel:
    def __init__(self):
        if os.name != "nt":
            raise OSError("Windows only")
        k = c.WinDLL("kernel32", use_last_error=True)
        self.open = _bind(k, "OpenFileMappingW", wt.HANDLE, wt.DWORD, wt.BOOL, wt.LPCWSTR)
        self.map = _bind(
            k, "MapViewOfFile", c.c_void_p, wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, c.c_size_t
        )
        self.unmap = _bind(k, "UnmapViewOfFile", wt.BOOL, c.c_void_p)
        self.close = _bind(k, "CloseHandle", wt.BOOL, wt.HANDLE)
        self.tick = _bind(k, "GetTickCount64", c.c_uint64)

    def poll(self, pid, previous):
        if type(pid) is not int or not 0 < pid <= MASK:
            raise ValueError("invalid process")
        handle = self.open(FILE_MAP_READ, False, f"Local\\DS4AnyGame.ER.1.{pid}")
        if not handle:
            return None
        try:
            view = self.map(handle, FILE_MAP_READ, 0, 0, SIZE)
            if not view:
                raise OSError("observer section is unavailable")
            try:
                for _ in range(3):
                    before = c.string_at(view, HEADER.size)
                    data = c.string_at(view, SIZE)
                    if before == data[: HEADER.size] == c.string_at(view, HEADER.size):
                        return decode(data, pid, self.tick() & MASK, previous)
                raise ValueError("observer is updating")
            finally:
                self.unmap(view)
        finally:
            self.close(handle)
