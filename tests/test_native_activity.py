"""No real daemon, user identifiers, audio or Windows permissions are needed."""

from pathlib import Path

import pytest

from dsany import native_activity as event

PAD = "02:03:04:05:06:07"
PORT = "usbip://127.0.0.1:3240/1-1"
START = f"T|daemon|INFO|Windows bridge started virtual={PORT} bluetooth=hid:{PAD} mock\n"
HID = "T|usb|INFO|hid out length=48 applied=yes report_id=2\n"
INPUT = "T|input-control|INFO|hid in forwarded count=1024\n"
PCM = "T|output|WARN|audio summary interval_us=999980 active=yes pcm_active=yes sent_delta=94\n"
OFF = dict(input=False, hid=False, pcm=False)


@pytest.fixture
def reader(tmp_path, monkeypatch):
    log = tmp_path / "daemon.log"
    log.write_text(START + HID + PCM, encoding="ascii")
    monkeypatch.setattr(event, "_log_path", lambda: log)
    holder = event.NativeActivity()
    holder.arm()

    def put(data="", ports=PORT, path=PORT):
        with log.open("ab") as stream:
            stream.write(data.encode("ascii"))
        holder.poll(PAD, path, ports)
        return holder.view()

    return holder, put, log


def test_no_backfill_and_only_recent_matching_aggregate_signals(reader, monkeypatch):
    holder, put, _ = reader
    now = 100
    monkeypatch.setattr(event.time, "monotonic", lambda: now)
    assert put() is None
    assert put(HID + PCM) is None
    assert put(START) == OFF
    assert put(INPUT) == {**OFF, "input": True}
    now += 4
    assert put(HID[:-2]) == {**OFF, "input": True}
    assert put(HID[-2:] + PCM) == dict(input=True, hid=True, pcm=True)
    now += 2.1
    assert holder.view() == dict(input=False, hid=True, pcm=True)
    now += 4
    assert holder.view() == OFF


def test_non_applied_or_empty_frames_and_private_values_never_appear(reader):
    holder, put, _ = reader
    assert (
        put(
            START
            + "T|input-control|INFO|hid in changed count=1 lx=55 ly=99\n"
            + HID.replace("applied=yes", "applied=no")
            + PCM.replace("sent_delta=94", "sent_delta=0")
            + PCM.replace("pcm_active=yes", "pcm_active=no")
            + INPUT.replace("1024", "0")
        )
        == OFF
    )
    assert PAD not in repr(vars(holder))
    assert "lx=55" not in repr(vars(holder))


@pytest.mark.parametrize(
    "row",
    [
        START.replace(PAD, "02:03:04:05:06:08"),
        START.replace("1-1", "1-2"),
        START + START,
        START + "T|daemon|INFO|Windows bridge stopped\n",
        START + "T|daemon|INFO|Windows bridge opening virtual=other\n",
        START + "x" * 4200 + "\n",
        START + "x" * (event._LIMIT + 1),
    ],
)
def test_ambiguous_data_turns_off_only_statistics(reader, row):
    holder, put, _ = reader
    assert put(row + HID) is None
    assert holder.path is None and put(START + INPUT) is None


def test_concurrent_export_disables_attribution(reader):
    _, put, _ = reader
    assert put(START + HID)["hid"]
    assert put(INPUT, PORT + "\n" + PORT.replace("1-1", "1-2")) is None


def test_rotated_log_fails_closed(reader):
    _, put, log = reader
    assert put(START + INPUT)["input"]
    log.rename(log.with_suffix(".old"))
    assert put(START + PCM) is None


def test_truncated_log_is_not_backfilled(reader):
    holder, put, log = reader
    assert put(START + INPUT)["input"]
    log.write_bytes(b"")
    holder.poll(PAD, PORT, PORT)
    assert holder.view() is None


def test_unavailable_or_inaccessible_log_is_optional(reader, monkeypatch):
    holder, put, _ = reader

    def deny(*_):
        raise PermissionError()

    monkeypatch.setattr(event, "_regular", deny)
    assert put(START + HID) is None
    holder.arm()
    assert holder.view() is None
    monkeypatch.setattr(event, "_log_path", lambda: None)
    assert event.NativeActivity().arm() is None


def test_metadata_poll_is_memory_only(reader, monkeypatch):
    holder, put, _ = reader
    assert put(START + PCM)["pcm"]

    def forbidden(*_):
        raise AssertionError("unexpected I/O")

    monkeypatch.setattr(Path, "open", forbidden)
    assert holder.view() == {**OFF, "pcm": True}
