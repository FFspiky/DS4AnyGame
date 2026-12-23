"""Load the Windows loopback backend with an explicit system DLL path."""

import os
import threading

_import_lock = threading.Lock()


def playback_endpoint(sc):
    """Refuse fuzzy device matches. A failed loopback must never use a microphone."""
    speaker = sc.default_speaker()
    if not speaker or not speaker.id:
        raise RuntimeError("未找到默认播放设备")
    loopback = sc.get_microphone(speaker.id, include_loopback=True)
    if not getattr(loopback, "isloopback", False) or loopback.id != speaker.id:
        raise RuntimeError("未找到匹配的播放回环设备")
    return speaker.name, loopback


def load_soundcard():
    import cffi

    with _import_lock:
        original = cffi.FFI.dlopen

        def system_dlopen(ffi, name, flags=0):
            if os.name == "nt" and name == "ole32":
                name = os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "System32", "ole32.dll")
            return original(ffi, name, flags)

        cffi.FFI.dlopen = system_dlopen
        try:
            import soundcard

            return soundcard
        finally:
            cffi.FFI.dlopen = original
