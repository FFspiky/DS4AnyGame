"""Offline Windows integration check. Run after building the observer and its replay example."""

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dsany.elden_stream import Channel  # noqa: E402
from dsany.eldenring import Reader  # noqa: E402
from dsany.game_signals import Reception, Session, Target  # noqa: E402
from dsany.generic import Motor  # noqa: E402
from dsany.protocol import OFF  # noqa: E402


def verify():
    output = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "adapters" / "eldenring" / "target"))
    dll = ctypes.CDLL(str((output / "release" / "ds4ag_er_observer.dll").resolve()))
    dll.ds4ag_elden_start.restype = ctypes.c_bool
    dll.ds4ag_elden_start.argtypes = []
    assert not dll.ds4ag_elden_start(), "foreign host must be rejected"
    channel = Channel()
    assert channel.poll(os.getpid(), 0) is None
    stream = Reader(False)
    stream.configure(ROOT)
    target = Target(1245620, "eldenring", ROOT, True, observer=True)
    session = Session(target, Reception())
    rest = (Motor(), Motor())
    events = []
    worst = 0
    times = []
    # Positive transport test only. Production still requires the exact verified
    # foreground Steam image. No process other than this fixture is a candidate.
    with subprocess.Popen(
        [str(output / "debug" / "examples" / "replay.exe")],
        stdout=subprocess.PIPE,
        stdin=subprocess.PIPE,
        text=True,
    ) as proc:
        stream.screen = SimpleNamespace(foreground_pid=lambda _: proc.pid)
        stream.channel = channel
        for i in range(64):
            proc.stdin.write("next\n")
            proc.stdin.flush()
            assert proc.stdout.readline().strip() == f"mock {i + 1}"
            start = time.monotonic()
            rows = stream.poll(start)
            times.append(time.monotonic() - start)
            session.accept((rows, stream.message, stream.unavailable), start)
            fx = session.render(start, rest)
            if 38 <= i <= 40:
                assert not stream.active and not fx
            else:
                assert stream.active and fx, (i, stream.message, rows, stream.head)
                worst = max(worst, session.state["age_ms"])
                if i in (6, 27, 31):
                    assert fx.right != OFF
                if i in (9, 32, 33):
                    assert fx.right == OFF
            events.extend((i, x["event"]) for x in rows if x["event"] not in ("state", "reset"))
            if i < 63:
                assert stream.poll(time.monotonic()) == []
        proc.stdin.close()
        assert proc.wait(timeout=2) == 0
        assert channel.poll(proc.pid, 64) is None
        assert stream.poll(time.monotonic()) == [dict(game="eldenring", event="reset")]
    expected = [
        (9, "er_release"),
        (10, "er_source"),
        (11, "er_loss"),
        (14, "er_block"),
        (19, "er_parry"),
        (21, "er_deflected"),
        (32, "er_shot"),
        (33, "er_arrow"),
        (50, "er_hurt"),
    ]
    assert events == expected, (events, expected)
    print("Synthetic channel only. Foreign host rejected. 64 frames, 3 pauses, 63 duplicate reads.")
    print("Events:", ", ".join(name for _, name in events))
    print(
        f"Max sample age {worst} ms. Median read {1e6 * sorted(times)[32]:.1f} us. Producer exit cleared."
    )


if __name__ == "__main__":
    verify()
