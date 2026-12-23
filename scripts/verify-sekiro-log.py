"""Offline counts from an existing fights CSV. Never opens the game or controller."""

import argparse
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dsany import sekiro  # noqa: E402


def audit(path, relative=False):
    """Bounded local replay. Accept an absent wall clock only in explicit offline mode."""
    if str(path).startswith("\\\\") or path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular local file")
    opener = gzip.open if path.suffix.lower() == ".gz" else open
    counts = Counter()
    accepted = rejected = rebased = 0
    remaining = 512 * 1024 * 1024
    tracker = sekiro.Tracker()
    with opener(path, "rb") as handle:
        if handle.readline(128).rstrip(b"\r\n") != sekiro.HEADER:
            raise ValueError("wrong CSV header")
        while line := handle.readline(1025):
            remaining -= len(line)
            if remaining < 0 or len(line) > 1024 or not line.endswith(b"\n"):
                raise ValueError("recording exceeds the limit or ends in a partial line")
            line = line.rstrip(b"\r\n")
            if relative:
                parts = line.split(b",", 2)
                if len(parts) == 3 and not parts[1]:
                    line = b",".join((parts[0], parts[0], parts[2]))
                    rebased += 1
            try:
                frame = sekiro.decode(line)
            except ValueError:
                rejected += 1
                tracker.reset()
                continue
            if frame is None:
                continue
            accepted += 1
            kind = tracker.observe(frame)
            if kind:
                counts[kind] += 1
    return dict(
        mode="offline",
        accepted_player_frames=accepted,
        rejected_rows=rejected,
        rows_using_relative_clock=rebased,
        events=dict(counts),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="Existing local .csv or .csv.gz")
    parser.add_argument(
        "--relative",
        action="store_true",
        help="Allow a missing wall clock in historical files. Live input always requires it.",
    )
    args = parser.parse_args()
    try:
        result = audit(args.file, args.relative)
    except (OSError, EOFError, ValueError) as error:
        parser.exit(2, f"Unable to replay this file ({type(error).__name__}). Check the export.\n")
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["accepted_player_frames"] else 1


if __name__ == "__main__":
    sys.exit(main())
