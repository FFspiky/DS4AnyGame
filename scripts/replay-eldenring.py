"""Read a caller-selected offline recording. Prints aggregate counts only.

No DLL loading, game access, controller output, RPC, log tailing, input or save
operations. A failed, duplicate or stale sample must not bridge two attacks.
"""

import argparse
import csv
import io
import json
import math
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dsany.elden_combat import Tracker  # noqa: E402
from dsany.elden_stream import MAX_AGE, Clip, Sample  # noqa: E402

_LIMIT = 65536
_CSV_REQUIRED = {"timestamp_us", "HeroHp", "HeroMaxHp", "HeroAnimId"}


def number(value, low=0, high=0x7FFFFFFF):
    if (
        isinstance(value, str)
        and 1 <= len(value) <= 20
        and value.removeprefix("-").isascii()
        and value.removeprefix("-").isdecimal()
    ):
        value = int(value)
    if type(value) is not int or not low <= value <= high:
        raise ValueError("integer out of range")
    return value


def milliseconds(value):
    if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 3600:
        raise ValueError("invalid queue clock")
    return round(value * 1000)


def gym(row):
    # The public recorder emits a string zero for some failed reads. Never
    # treat a zero HP/animation observation as death, a hit, or a cancellation.
    ms = number(row["timestamp_us"], 0, 2**63 - 1) // 1000
    ident = number(row["HeroAnimId"], 1)
    hp = number(row["HeroHp"], 1)
    maximum = number(row["HeroMaxHp"], 1)
    sample = Sample(ms, hp, maximum, (Clip(ident),)).validate()
    # NpcId refers to an environment-selected NPC, not necessarily the locked
    # enemy. Keep it entirely separate from the game's last-hit evidence.
    npc = None
    if all(k in row for k in ("NpcId", "NpcHp", "NpcMaxHp")):
        entity = number(row["NpcId"], -1)
        life = number(row["NpcHp"], -1)
        cap = number(row["NpcMaxHp"], -1)
        anim = number(row.get("NpcAnimId", 0), -1)
        if entity > 0 and 0 < life <= cap and anim >= 0:
            npc = (entity, life, cap, anim)
    return sample, npc


def state(row):
    if not isinstance(row, dict) or any(row.get(k) for k in ("animError", "hp_error", "error")):
        raise ValueError("read failed")
    q = row["queue"]
    if not isinstance(q, list) or len(q) != 10:
        raise ValueError("incomplete motion queue")
    clips = []
    for entry in q:
        if not isinstance(entry, list) or len(entry) != 4:
            raise ValueError("invalid motion")
        ident = number(entry[0], -1)
        clips.append(
            Clip(ident, milliseconds(entry[1]), milliseconds(entry[3])) if ident > 0 else Clip()
        )
    number(row["write"], 0, 9)
    hp, cap = (
        (number(row["hp"], 1), number(row["max_hp"], 1)) if "hp" in row or "max_hp" in row else (1, 1)
    )
    # These logs contain weapon IDs, not wepType or projectile ownership.
    return Sample(
        number(row["ms"]),
        hp,
        cap,
        tuple(clips),
        read=number(row["read"], 0, 9),
        left=max(0, number(row.get("left", 0), -1)),
        right=max(0, number(row.get("right", 0), -1)),
        style=number(row.get("style", 0), 0, 3),
    ).validate(), None


def milestone(row):
    if not isinstance(row, dict) or not isinstance(row["token"], str) or not row["token"]:
        raise ValueError("invalid marker")
    ts = row["ts"]
    if not isinstance(ts, str) or datetime.fromisoformat(ts).tzinfo is None:
        raise ValueError("unknown time base")
    return "location" if number(row["flag"], 0, 0xFFFFFFFF) == 0 else "flag"


def _csv_line(line):
    return next(csv.reader([line], strict=True))


def _lines(fp):
    while True:
        data = fp.readline(_LIMIT + 1)
        if not data:
            break
        if len(data) > _LIMIT:
            raise ValueError("line too long")
        yield data


def analyse(fp, kind):
    if kind not in ("eldengym", "er-state", "watcher"):
        raise ValueError("unknown format")
    tracker = Tracker()
    counts = Counter()
    events = Counter()
    lines = _lines(fp)
    if kind == "eldengym":
        columns = _csv_line(next(lines, "").lstrip("\ufeff"))
        if len(columns) != len(set(columns)) or not _CSV_REQUIRED.issubset(columns):
            raise ValueError("expected a Siphon memory_data.csv header")
    prev = None
    npc = None
    for line in lines:
        counts["rows"] += 1
        try:
            if kind == "watcher":
                counts[milestone(json.loads(line))] += 1
                continue
            s, other = (
                gym(dict(zip(columns, _csv_line(line), strict=True)))
                if kind == "eldengym"
                else state(json.loads(line))
            )
        except (
            KeyError,
            ValueError,
            TypeError,
            OverflowError,
            RecursionError,
            csv.Error,
            StopIteration,
        ):
            counts["rejected"] += 1
            tracker.reset()
            prev = npc = None
            continue
        if prev is not None and (s.stamp <= prev or s.stamp - prev > MAX_AGE):
            counts["discontinuities"] += 1
            tracker.reset()
            npc = None
        if npc and other and npc[0] == other[0] and npc[2] == other[2]:
            if other[1] < npc[1]:
                counts["npc_hp_decrease_unattributed"] += 1
            if npc[3] and other[3] and npc[3] != other[3]:
                counts["npc_animation_change"] += 1
        npc = other
        prev = s.stamp
        counts["samples"] += 1
        for event in tracker.observe(s):
            if event["event"] == "state":
                if event["phase"]:
                    counts[event["phase"] + "_frames"] += 1
            elif event["event"].startswith("er_"):
                events[event["event"]] += 1
    return {"mode": "replay_only", "format": kind, "counts": dict(counts), "events": dict(events)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=("eldengym", "er-state", "watcher"))
    parser.add_argument("recording", type=Path)
    args = parser.parse_args()
    try:
        source = args.recording
        if str(source).startswith(("\\\\", "//")) or source.suffix.lower() not in {
            ".csv",
            ".json",
            ".txt",
            ".jsonl",
        }:
            raise ValueError("expected a local recording")
        path = source.resolve(strict=True)
        if (
            str(path).startswith(("\\\\", "//"))
            or not path.is_file()
            or path.stat().st_size > 512 * 1024 * 1024
        ):
            raise ValueError("invalid source")
        with path.open("rb") as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as f:
            result = analyse(f, args.format)
        print(json.dumps(result, indent=2))
        return 0 if result["counts"].get("rows", 0) > result["counts"].get("rejected", 0) else 1
    except (OSError, ValueError, csv.Error, StopIteration, OverflowError):
        parser.error("Cannot read this local recording. Check its format, encoding and size.")


if __name__ == "__main__":
    raise SystemExit(main())
