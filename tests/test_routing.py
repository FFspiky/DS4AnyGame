import threading

import pytest

from dsany.engine import Engine
from dsany.library import Library
from dsany.routing import GameRouter
from dsany.running import choose


def stub_library(tmp):
    games = {
        1091500: "Cyberpunk 2077",
        2483190: "Forza Horizon 6",
        1234: "Action RPG",
        2345: "Native",
        1174180: "Red Dead Redemption 2",
    }
    cap = {
        key: {"route": "native", "features": ["haptics"], "sources": ["https://example.org/game"]}
        for key in (1091500, 2345)
    }
    cap[1234] = {"route": "native", "features": [], "sources": []}
    mod = tmp / games[1091500] / "bin/x64/plugins/cyber_engine_tweaks/mods/DS4AnyGame"
    mod.mkdir(parents=True, exist_ok=True)
    (mod / "init.lua").touch()
    (mod / "telemetry.lua").touch()
    (mod / "revision.txt").touch()
    (mod.parents[2] / "cyber_engine_tweaks.asi").touch()

    def scan():
        return [
            dict(store="steam", id=str(key), name=title, path=tmp / title, executables=["Game.exe"])
            for key, title in games.items()
        ]

    return Library(tmp, root=tmp, scanner=scan, capabilities=cap)


class FakeBridge:
    def __init__(self, engine):
        self.engine = engine
        self.admin = True
        self.registered = False
        self.fail = False
        self.starts = 0

    def start(self):
        self.starts += 1
        if self.fail:
            raise RuntimeError("USB endpoint missing")
        self.registered = True
        self.engine.mode = "native"

    def status(self):
        return {
            "installed": True,
            "admin": self.admin,
            "active": self.registered,
            "registered": self.registered,
        }

    def stop(self):
        self.registered = False


@pytest.fixture
def router(tmp_path):
    engine = Engine(tmp_path)
    engine.device.status.update(connected=True, transport="Bluetooth")
    lib = stub_library(tmp_path)
    return GameRouter(engine, lib, FakeBridge(engine), threading.RLock())


def test_known_capability_only_and_native_priority(router):
    assert router.library.items[1234]["route"] == "generic"
    assert router.library.items[1091500]["route"] == "native"
    router.update(1091500, 1)
    assert router.snapshot["route"] == "native" and router.bridge.registered
    router.update(1091500, 5)
    assert router.bridge.starts == 1
    router.update(2483190, 9)
    assert not router.bridge.registered and router.engine.game_profile == "racing"
    router.update(1234, 10)
    assert router.engine.mode == "xinput" and router.engine.game_profile == "auto"
    router.update(None, 11)
    assert router.engine.mode == "xinput"
    router.update(None, 14)
    assert router.engine.mode == "steam"
    assert router.engine.game_profile is None


def test_admin_unavailable_prefers_installed_plugin(router):
    router.bridge.admin = False
    router.update(1091500, 10)
    assert router.snapshot["route"] == "plugin"
    assert router.snapshot["requested"] == "native"
    assert "管理员" in router.snapshot["error"]
    router.update(2345, 11)
    assert router.snapshot["route"] == "generic" and router.engine.mode == "xinput"


def test_bridge_failure_does_not_loop_or_withhold_fallback(router):
    router.bridge.fail = True
    for n in range(10):
        router.update(2345, n + 10)
    assert router.bridge.starts == 1 and router.engine.mode == "xinput"
    assert "USB" in router.snapshot["error"]


def test_no_controller_waits_for_bt(router):
    router.engine.device.status.update(connected=False, transport=None)
    router.update(2345, 10)
    assert not router.bridge.registered
    router.engine.device.status.update(connected=True, transport="Bluetooth")
    router.update(2345, 12)
    assert router.bridge.registered


def test_override_persists_and_manual_is_only_one_session(router):
    router.configure(key=1091500, route="plugin")
    router.update(1091500, 10)
    assert router.snapshot["route"] == "plugin"
    router.choose_mode("xinput")
    router.update(1091500, 20)
    assert router.engine.mode == "xinput" and router.snapshot["manual"]
    router.update(None, 24)
    router.update(None, 27)
    assert router.engine.mode == "steam"
    again = GameRouter(router.engine, router.library, router.bridge, threading.RLock())
    assert again.rules == {1091500: "plugin"}
    again.configure(key=1091500, route="auto")
    assert again.rules == {}


def test_paused_never_auto_activates(router):
    router.engine.emergency_stop()
    router.update(2345, 10)
    assert not router.bridge.registered and not router.engine.enabled
    router.choose_mode("xinput")
    assert not router.engine.enabled
    with pytest.raises(ValueError):
        router.engine.test_effect("right")


def test_detection_checks_install_paths_and_ignores_crash_handlers():
    games = {1: {"store": "steam"}, 2: {"store": "steam"}}
    catalog = {1: (r"C:\Games\Foo", {"game.exe"}), 2: (r"D:\Games\Foo", {"game.exe"})}
    assert choose(games, catalog, [(r"C:\Games\Foo2\game.exe", True)], 0) is None
    assert choose(games, catalog, [(r"C:\Games\Foo\crash-handler.exe", True)], 0) is None
    assert choose(games, catalog, [(r"D:\Games\Foo\bin\Game.exe", True)], 1) == 2
    assert choose(games, catalog, [], 1) == 1
    assert choose(games, catalog, [(r"C:\Games\Foo\game.exe", False)], 0, 1) == 1


def test_router_does_not_persist_automatic_profile(router):
    router.engine.configure({"profile": "bow"})
    router.update(2483190, 10)
    assert router.engine.profile == "bow" and router.engine.game_profile == "racing"
    assert router.engine.render(12).source == "idle"
    router.configure(enabled=False)
    assert router.engine.mode == "steam" and router.engine.game_profile is None
    assert router.engine.render(14).source == "preset"


def test_generic_falls_back_on_missing_bus(router):
    router.update(1234, 10)
    router.engine.device.status["xinput_error"] = "unavailable"
    router.update(1234, 11)
    assert router.engine.mode == "steam" and "ViGEm" in router.snapshot["error"]
    router.engine.device.status["xinput_error"] = None
    router.update(1234, 14)
    assert router.engine.mode == "steam"


def test_stale_override_target_is_not_accepted(router):
    with pytest.raises(ValueError):
        router.configure(key=800, route="native")


def test_catalog_revision_changes_only_for_actual_changes(router):
    before = router.library.revision
    router.library.refresh()
    assert router.library.revision == before
    (router.library.paths[1174180]).mkdir()
    for name in ("DS4AnyGame.RDR2.asi", "ScriptHookRDR2.dll", "dinput8.dll"):
        (router.library.paths[1174180] / name).touch()
    router.library.refresh()
    assert router.library.revision == before + 1


def test_generic_style_is_per_game_independent_of_global_and_reversible(router):
    router.configure(key=1234, style="pistol")
    router.update(1234, 10)
    assert router.engine.render(10).right[0] == 0x25
    router.update(2483190, 11)
    assert router.engine.game_style == "auto"
    router.update(1234, 12)
    router.configure(key=1234, style="bow")
    assert router.engine.render(13).right[0] == 0x22
    router.update(None, 14, immediate=True)
    assert router.engine.game_style == "auto" and router.engine.profile == "auto"
    reopened = GameRouter(router.engine, router.library, router.bridge, threading.RLock())
    assert reopened.styles == {1234: "bow"} and reopened.rules == {}
    reopened.configure(key=1234, style="auto")
    assert reopened.styles == {}
    with pytest.raises(ValueError):
        router.configure(key=1234, style="invalid")


def test_automatic_native_uses_real_usb_even_without_admin(router):
    router.bridge.admin = False
    router.engine.device.status.update(transport="USB")
    router.update(2345, 1)
    assert router.snapshot["route"] == "usb" and not router.bridge.starts
    assert router.engine.mode == "usb" and router.engine.render(1).source == "native"
    with pytest.raises(ValueError):
        router.engine.test_effect("right")
    router.engine.device.status.update(connected=True, transport="Bluetooth")
    router.update(2345, 2)
    assert router.engine.mode == "xinput"


def test_monitor_rollback_does_not_cause_repeated_attach(router):
    router.update(2345, 10)
    assert router.bridge.starts == 1
    router.bridge.registered = False
    router.engine.mode = "steam"
    status = router.bridge.status
    router.bridge.status = lambda: {**status(), "error": "USB removed"}
    for i in range(15):
        router.update(2345, 11 + i)
    assert router.bridge.starts == 1
    assert router.engine.mode == "xinput" and "USB removed" in router.snapshot["error"]


def test_pending_cleanup_never_overwrites_exclusive_mode(router):
    router.update(2345, 10)
    status = router.bridge.status
    router.bridge.status = lambda: {**status(), "cleanup_pending": True, "error": "busy"}
    router.update(1234, 11)
    assert router.snapshot["error"] == "busy" and router.engine.mode == "native"
    with pytest.raises(RuntimeError):
        router.choose_mode("native")
    router.bridge.status = status
    router.update(1234, 12)
    assert router.engine.mode == "xinput"


def test_paused_status_does_not_report_previous_game(router):
    router.update(2483190, 1)
    router.engine.emergency_stop()
    router.update(1234, 2)
    assert router.snapshot["route"] == "idle" and router.snapshot["error"] is None


def test_managed_native_readiness_drives_automatic_routes(router):
    router.bridge.admin = False
    ready = False
    original = router.bridge.status

    def status():
        return {
            **original(),
            "can_bridge": ready,
            "broker": {"ready": ready, "state": "ready" if ready else "uninstalled"},
        }

    router.bridge.status = status
    router.update(1091500, 1)
    assert router.route == "plugin" and router.bridge.starts == 0
    ready = True
    for n in range(2):
        router.update(1091500, 10 * n + 2)
        assert router.route == "native" and router.bridge.registered
        router.update(2483190, 10 * n + 3)
        assert router.route == "forza" and not router.bridge.registered
        router.update(1234, 10 * n + 4)
        assert router.route == "generic" and router.engine.mode == "xinput"
        router.update(None, 10 * n + 5, immediate=True)
        assert router.engine.mode == "steam"
    assert router.bridge.starts == 2


def test_only_a_durable_reconnect_retries_a_failed_native_handoff(router):
    router.bridge.fail = True
    router.update(2345, 1)
    router.engine.device.status.update(connected=False, transport=None)
    router.update(2345, 2)
    router.engine.device.status.update(connected=True, transport="Bluetooth")
    router.update(2345, 3)
    assert router.bridge.starts == 1
    router.engine.device.status.update(connected=False, transport=None)
    router.update(2345, 4)
    router.bridge.fail = False
    router.engine.device.status.update(connected=True, transport="Bluetooth")
    router.update(2345, 9)
    assert router.bridge.starts == 2 and router.route == "native"
