from types import SimpleNamespace

import pytest

from dsany import audio
from dsany.engine import Engine


def test_never_open_a_mic_or_different_endpoint():
    speaker = SimpleNamespace(id="out", name="speaker")
    for target in (
        None,
        SimpleNamespace(id="out", isloopback=False),
        SimpleNamespace(id="other", isloopback=True),
    ):
        sc = SimpleNamespace(
            default_speaker=lambda: speaker, get_microphone=lambda *a, target=target, **kw: target
        )
        with pytest.raises(RuntimeError):
            audio.playback_endpoint(sc)


def test_retry_limited_and_old_samples_removed(tmp_path, monkeypatch):
    e = Engine(tmp_path)
    e.audio_enabled = True
    delays = []
    e.audio_frames.append((1, []))

    def wait(seconds):
        if not e.audio_enabled:
            e.stop_event.set()
        else:
            delays.append(seconds)

    def fail():
        raise RuntimeError("temporarily unavailable")

    monkeypatch.setattr(e.stop_event, "wait", wait)
    monkeypatch.setattr(audio, "load_soundcard", fail)
    e.audio_loop()
    assert delays == [0.25, 0.75, 1.5, 3.0]
    assert not e.audio_enabled and not e.audio_frames


def test_resume_after_transient_failure_and_stop_on_native_handoff(tmp_path, monkeypatch):
    e = Engine(tmp_path)
    e.audio_enabled = True
    attempts = []

    class Fake:
        id, name, isloopback = "playback", "playback", True

        def recorder(self, **_):
            return self

        def __enter__(self):
            return self

        def record(self, **_):
            e.mode = "native"
            e.stop_event.set()
            raise RuntimeError("closed by handoff")

        def __exit__(self, *_):
            return False

    def sc():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("interrupted")
        return SimpleNamespace(default_speaker=Fake, get_microphone=lambda *a, **kw: Fake())

    monkeypatch.setattr(audio, "load_soundcard", sc)
    monkeypatch.setattr(e.stop_event, "wait", lambda seconds: None)
    e.audio_loop()
    assert len(attempts) == 2
    assert e.audio_enabled and not e.audio_frames
