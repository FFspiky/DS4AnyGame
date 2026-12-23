"""Minimal, shareable support report. Never serialize the live status object."""

import math
import re

from . import VERSION
from .broker import MESSAGES

_MODES = "steam xinput native usb"
_ROUTES = "idle manual native usb forza plugin steam generic"
_NATIVE = (
    "idle checking releasing attaching verifying active reconnecting stopping cleanup_pending error"
)
_SERVICE = (
    "disabled checking ready stopped busy uninstalled unreachable mismatch review cleanup incompatible"
)


def _value(value, choices):
    return value if isinstance(value, str) and value in choices.split() else None


def _metrics(row, keys):
    # Explicit scalar types only. In particular, never pass through a free-form
    # error string, even if a later adapter puts a path or raw exception in it.
    return {
        key: value
        for key in keys.split()
        if type(value := row.get(key)) in (bool, int, float) and math.isfinite(value)
    }


def _error(row):
    error = row.get("error")
    if not error:
        return None
    return next((key for key, message in MESSAGES.items() if message == error), "OTHER")


def shareable(status):
    device = status["device"]
    routing = status["routing"]
    native = status["native"]
    service = native.get("broker") or {}
    version = service.get("version")
    return {
        "schema": 1,
        "version": VERSION,
        "mode": _value(status.get("mode"), _MODES),
        **_metrics(status, "enabled keep_alive audio_enabled strength trigger_strength road_strength"),
        "device": {
            "transport": _value(device.get("transport"), "Bluetooth USB"),
            **_metrics(
                device,
                "connected input_hz xinput keepalives disconnects invalid_reports "
                "writes haptic_packets haptic_gaps active_gaps active_max_ms",
            ),
            "error": bool(device.get("error")),
            "xinput_error": bool(device.get("xinput_error")),
        },
        "routing": {
            **_metrics(routing, "enabled manual"),
            "route": _value(routing.get("route"), _ROUTES),
            "requested": _value(routing.get("requested"), _ROUTES),
            "error": _error(routing),
        },
        "native": {
            **_metrics(
                native, "installed active registered admin cleanup_pending can_bridge via_service"
            ),
            "state": _value(native.get("state"), _NATIVE),
            "error": _error(native),
            "broker": {
                **_metrics(
                    service,
                    "ready installed review setup_ready controller_matches cleanup busy pending",
                ),
                "version": version
                if isinstance(version, str) and re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,4}){2}", version)
                else None,
                "state": _value(service.get("state"), _SERVICE),
                "error": _error(service),
            },
        },
        "sources": {
            name: {
                **_metrics(source, "port bound active packets rejected"),
                "error": bool(source.get("error")),
            }
            for name in ("forza", "f1", "dsx", "events")
            if (source := status["sources"].get(name))
        },
        "rumble": _metrics(status["rumble"], "updates"),
    }
