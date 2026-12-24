"""Automatic routing with a reversible per-game session and explicit overrides."""

import json
import logging
import threading
import time
from pathlib import Path

from . import elden_online
from .addons import cs2_key
from .game_signals import consent_id, fight_consent, observer_consent, target_for
from .generic import STYLES
from .running import RunningGames

ROUTES = ("auto", "native", "forza", "plugin", "generic", "steam")
NAMES = {
    "usb": "USB 直连",
    "native": "原生桥接",
    "forza": "赛车遥测",
    "plugin": "游戏插件",
    "generic": "通用反馈",
    "steam": "Steam 协作",
    "manual": "手动模式",
    "idle": "待机",
}
FALLBACK = {
    "re4": "plugin",
    "sts1": "plugin",
    "sts2": "plugin",
    "cs2": "plugin",
    "ror2": "plugin",
    "cyberpunk": "plugin",
    "rdr2": "plugin",
    "hollowknight": "plugin",
    "forza": "forza",
    "f1": "forza",
    "assetto": "forza",
}


class GameRouter:
    def __init__(self, engine, library, bridge, switching, watch=None):
        self.engine = engine
        self.library = library
        self.bridge = bridge
        self.switching = switching
        self.watch = watch or RunningGames()
        self.stop_event = threading.Event()
        self.changed = threading.Event()
        self.thread = None
        self.path = Path(engine.runtime) / "routing.json"
        try:
            data = json.loads(self.path.read_text("utf-8-sig"))
            if not isinstance(data, dict) or not isinstance(data.get("games", {}), dict):
                raise ValueError()
        except (OSError, ValueError):
            data = {}
        self.automatic = data.get("enabled") is not False
        self.rules = {
            int(k): v
            for k, v in data.get("games", {}).items()
            if k.isascii() and k.isdigit() and len(k) <= 13 and v in ROUTES
        }
        styles = data.get("styles", {})
        self.styles = (
            {
                int(k): v
                for k, v in styles.items()
                if k.isascii() and k.isdigit() and len(k) <= 13 and v in STYLES
            }
            if isinstance(styles, dict)
            else {}
        )
        hud = data.get("hud", {})
        self.consents = (
            {
                int(k): v
                for k, v in hud.items()
                if k in ("814380", "1245620") and isinstance(v, str) and len(v) == 64
            }
            if isinstance(hud, dict)
            else {}
        )
        observer = data.get("observer")
        self.observer = observer if isinstance(observer, str) and len(observer) == 64 else None
        self.er_pad = elden_online.DEFAULT
        pad = data.get("er_pad")
        if isinstance(pad, list) and len(pad) == 2 and elden_online.valid(*pad):
            self.er_pad = tuple(pad)
        combat = data.get("combat")
        self.combat = combat if isinstance(combat, str) and len(combat) == 64 else None
        self.current = None
        self.saved = None
        self.manual = False
        self.applied = None
        self.missing_since = None
        self.error = None
        self.route = "idle"
        self.requested = "idle"
        self.reason = "未检测到运行中的游戏"
        self.failed = None
        self.last_session = 0
        self.next_cleanup = 0
        self.await_reconnect = None
        self.previous_service = None
        self.last_attempt = 0
        self.snapshot = {}
        self.publish()

    def publish(self):
        game = self.library.items.get(self.current)
        target = None
        if (
            game
            and self.automatic
            and not self.manual
            and self.engine.enabled
            and self.route in ("generic", "steam", "plugin")
            and self.engine.mode in ("xinput", "steam")
        ):
            target = target_for(
                game,
                self.library.paths.get(self.current),
                self.consents,
                self.combat,
                self.engine.runtime,
                self.observer,
                self.er_pad
                if self.route in ("generic", "steam")
                and getattr(self.engine, "game_style", "auto") == "auto"
                and self.styles.get(self.current, "auto") == "auto"
                else None,
            )
        self.engine.select_signals(target)
        self.snapshot = dict(
            enabled=self.automatic,
            game=game and {k: game[k] for k in ("id", "title", "cover", "store")},
            route=self.route,
            label=NAMES[self.route],
            requested=self.requested,
            reason=self.reason,
            error=self.error,
            manual=self.manual,
            count=len(self.library.items),
            revision=self.library.revision,
            rule=self.rules.get(self.current, "auto"),
            profile=self.engine.game_profile or self.engine.profile,
        )

    def start(self):
        self.thread = threading.Thread(target=self.run, name="Game-router", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.changed.set()
        if self.thread:
            self.thread.join(5)

    def run(self):
        next_scan = time.monotonic() + 90
        while not self.stop_event.is_set():
            try:
                if time.monotonic() >= next_scan:
                    next_scan = time.monotonic() + 90
                    with self.switching:
                        self.library.refresh()
                        self.engine.cyberpunk.configure(
                            self.library.adapter_path("cyberpunk", self.current)
                        )
                found = self.watch.current(self.library, self.current)
                with self.switching:
                    if not self.stop_event.is_set():
                        self.update(found, time.monotonic())
            except Exception as e:
                if self.error != str(e):
                    logging.getLogger("dsany.routing").exception("Game detection error")
                    self.engine.log("游戏检测出错 · " + str(e)[:100])
                self.error = str(e)[:140]
                self.publish()
            self.changed.wait(0.8)
            self.changed.clear()

    def configure(
        self,
        enabled=None,
        key=None,
        route=None,
        style=None,
        hud=None,
        combat=None,
        observer=None,
        er_scheme=None,
        er_power=None,
    ):
        with self.switching:
            rules = dict(self.rules)
            styles = dict(self.styles)
            consents = dict(self.consents)
            er = self.observer
            pad = self.er_pad
            record = self.combat
            changing = any(
                v is not None for v in (route, style, hud, combat, observer, er_scheme, er_power)
            )
            if key is not None or changing:
                if key not in self.library.items or not changing:
                    raise ValueError("游戏或反馈方案无效")
                if er_scheme is not None or er_power is not None:
                    pad = (
                        er_scheme if er_scheme is not None else pad[0],
                        er_power if er_power is not None else pad[1],
                    )
                    if not observer_consent(
                        self.library.items[key], self.library.paths.get(key)
                    ) or not elden_online.valid(*pad):
                        raise ValueError("只支持艾尔登法环本体的手柄手感设置")
                if observer is not None:
                    token = observer_consent(self.library.items[key], self.library.paths.get(key))
                    if not token or type(observer) is not bool:
                        raise ValueError("此游戏不支持艾尔登法环离线动作读取")
                    er = token if observer else None
                if combat is not None:
                    token = fight_consent(self.library.items[key], self.library.paths.get(key))
                    if not token or type(combat) is not bool:
                        raise ValueError("此游戏不支持离线战斗记录")
                    record = token if combat else None
                if hud is not None:
                    token = consent_id(self.library.items[key], self.library.paths.get(key))
                    if not token or type(hud) is not bool:
                        raise ValueError("此游戏不支持状态栏识别")
                    if hud:
                        consents[key] = token
                    else:
                        consents.pop(key, None)
                if route is not None:
                    if route not in ROUTES:
                        raise ValueError("反馈方案无效")
                    if route == "auto":
                        rules.pop(key, None)
                    else:
                        rules[key] = route
                if style is not None:
                    if style not in STYLES:
                        raise ValueError("通用手感无效")
                    if style == "auto":
                        styles.pop(key, None)
                    else:
                        styles[key] = style
            automatic = self.automatic if enabled is None else enabled
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    {
                        "enabled": automatic,
                        "games": rules,
                        "styles": styles,
                        "hud": consents,
                        "combat": record,
                        "observer": er,
                        "er_pad": pad,
                    },
                    indent=2,
                ),
                "utf-8",
            )
            tmp.replace(self.path)
            if (
                rules != self.rules
                or styles != self.styles
                or consents != self.consents
                or record != self.combat
                or er != self.observer
                or pad != self.er_pad
            ):
                self.library.revision += 1
            self.rules = rules
            self.styles = styles
            self.consents = consents
            self.observer = er
            self.er_pad = pad
            self.combat = record
            self.automatic = automatic
            if enabled is not None or (
                key == self.current and (route is not None or style is not None)
            ):
                self.manual = False
                self.applied = self.failed = None
                self.update(self.current, time.monotonic(), immediate=True)
            self.publish()
            if hud is False or combat is False or observer is False:
                self.engine.clear_reception(key)
            self.changed.set()
            return self.snapshot

    def set_mode(self, mode):
        e = self.engine
        state = self.bridge.status()
        if mode == e.mode and not state.get("cleanup_pending"):
            return
        if state.get("cleanup_pending") and mode == "native":
            raise RuntimeError(state.get("error") or "上次桥接仍在释放，请先停止原生模式")
        if mode == "native":
            if not e.enabled:
                raise ValueError("请先恢复反馈")
            self.bridge.start()
        else:
            if e.mode == "native" or state.get("registered") or state.get("cleanup_pending"):
                self.bridge.stop()
            if mode == "usb" and e.device.status.get("transport") != "USB":
                raise ValueError("USB 手柄已断开，请检查连接")
            with e.lock:
                e._reset_signals()
                e.mode = mode
        e.log(
            "输入模式 · "
            + {"steam": "Steam 协作", "xinput": "Xbox 通用", "native": "原生桥接", "usb": "USB 直连"}[
                mode
            ]
        )

    def choose_mode(self, mode):
        with self.switching:
            if mode == "native" and self.engine.device.status.get("transport") == "USB":
                if not self.engine.enabled:
                    raise ValueError("请先恢复反馈")
                mode = "usb"
            self.set_mode(mode)
            self.manual_override()

    def manual_override(self):
        # A deliberate change while playing takes precedence until this game exits.
        with self.engine.lock:
            self.engine.game_profile = None
            self.engine.game_style = "auto"
            self.engine.restrict_sources = False
            self.engine._reset_signals()
        if self.current is not None:
            self.manual = True
            self.route = "manual"
            self.reason = "本次游戏已手动调整，退出游戏后恢复"
            self.error = None
        self.publish()

    def _restore(self):
        e = self.engine
        if self.saved is not None:
            target = self.saved
            if target == "native" and not e.enabled:
                target = "steam"
            if target == "usb" and e.device.status.get("transport") != "USB":
                target = "steam"
            try:
                self.set_mode(target)
            except (ValueError, OSError, RuntimeError) as exc:
                e.log("恢复原输入模式失败 · " + str(exc)[:160])
                if e.mode == "native":
                    raise
                self.set_mode("steam")
        with e.lock:
            if e.game_profile is not None:
                e._reset_signals()
            e.game_profile = None
            e.game_style = "auto"
        self.saved = None

    def plan(self, game):
        override = self.rules.get(game["id"], "auto")
        requested = override if override != "auto" else game["route"]
        if FALLBACK.get(requested) == "plugin":
            requested = "plugin" if game["adapter_ready"] else "generic"
        if requested == "native":
            native = self.bridge.status()
            fallback = FALLBACK.get(game["adapter"]) if game["adapter_ready"] else None
            why = None
            if self.engine.device.status["transport"] == "USB" and self.engine.mode != "native":
                return requested, "usb", None, "已通过 USB 连接，游戏可直接使用手柄", None
            if not native.get("installed"):
                why = "未安装原生桥接组件"
            elif self.engine.mode != "native" and not native.get("can_bridge", native.get("admin")):
                broker = native.get("broker") or {}
                why = broker.get("error") or (
                    "自动桥接正在准备"
                    if broker.get("pending") or broker.get("state") == "checking"
                    else "请在诊断页完成首次管理员授权"
                )
            elif self.failed:
                why = self.failed
            if why:
                return (
                    requested,
                    fallback or "generic",
                    "racing" if fallback == "forza" else "auto",
                    "已改用" + NAMES[fallback or "generic"],
                    why,
                )
            return (
                requested,
                "native",
                None,
                "游戏支持原生 DualSense 反馈" if override == "auto" else "按此游戏的指定方案接管",
                None,
            )
        if requested == "forza":
            return requested, requested, "racing", "按车辆遥测驱动扳机和握把", None
        if requested == "plugin":
            return requested, requested, "mods", "优先采用游戏动作和状态数据", None
        if requested == "steam":
            return requested, requested, "auto", "使用 Steam 输入和已接入的游戏数据", None
        tune = game.get("tuning")
        if tune and getattr(self, "styles", {}).get(game["id"], "auto") == "auto":
            return (
                "generic",
                "generic",
                "auto",
                f"Xbox 震动 · {tune['name']} · 按游戏震动与手柄输入调节",
                None,
            )
        return "generic", "generic", "auto", "优先游戏插件，没有游戏数据时接收 Xbox 震动", None

    def update(self, key, now, immediate=False):
        e = self.engine
        if key not in self.library.items:
            key = None
        if e.mode == "usb" and e.device.status.get("transport") != "USB":
            self.set_mode("steam")
        bridge = self.bridge.status()
        service = bridge.get("broker", {})
        if bridge.get("cleanup_pending") and bridge.get("via_service") and now >= self.next_cleanup:
            self.next_cleanup = now + 3
            try:
                self.bridge.stop()
            except (ValueError, RuntimeError, OSError):
                pass
            bridge = self.bridge.status()
        if bridge.get("cleanup_pending"):
            self.route = "manual"
            self.error = self.bridge.status().get("error")
            self.reason = "等待释放原生桥接，请在诊断页重试"
            self.publish()
            return
        if key is None and self.current is not None and not immediate:
            if self.missing_since is None:
                self.missing_since = now
            if now - self.missing_since < 2:
                return
        else:
            self.missing_since = None
        if key != self.current:
            if self.current is not None:
                self._restore()
                e.log("游戏已退出 · 已恢复输入模式")
            self.current = key
            game = self.library.items.get(key)
            if game and game.get("adapter") == "cs2":
                e.set_context(game, cs2_key(self.library.paths[key]))
            elif game and game.get("adapter") == "re4" and game.get("adapter_ready"):
                e.set_context(game, re4_root=self.library.paths[key])
            else:
                e.set_context(game)
            e.cyberpunk.configure(self.library.adapter_path("cyberpunk", key))
            self.error = self.failed = self.applied = None
            self.manual = False
            self.await_reconnect = None
            self.missing_since = None
            self.last_session = now
            if key is not None:
                e.log("检测到游戏 · " + self.library.items[key]["title"])
        e.restrict_sources = key is not None and self.automatic and not self.manual
        if key is None or not self.automatic:
            if self.saved is not None:
                self._restore()
            self.route = self.requested = "idle" if key is None else "manual"
            self.reason = "未检测到运行中的游戏" if self.automatic else "自动匹配已关闭"
            self.error = self.applied = None
            self.publish()
            return
        if self.manual:
            self.publish()
            return
        if not e.enabled:
            self.route = self.requested = "idle"
            self.error = None
            self.applied = None
            self.reason = "反馈已暂停"
            self.publish()
            return
        if self.saved is None:
            self.saved = e.mode
        game = self.library.items[key]
        # The bridge monitor can revoke ownership after a verified session
        # loses its virtual USB endpoint. Do not reattach over and over.
        if self.applied and self.applied[0] == "native" and e.mode != "native":
            failure = self.bridge.status().get("error")
            if failure:
                self.failed = "原生桥接中断 · " + str(failure)[:120]
        # Retry once after a real state transition, never on an unchanged
        # failing setup. Native handoff intentionally parks the HID worker,
        # so its disconnected flag alone is not evidence of a new device.
        ready = service.get("ready")
        if self.failed and e.mode != "native" and not self.failed.startswith("Xbox"):
            if not e.device.status.get("connected"):
                if self.await_reconnect is None:
                    self.await_reconnect = now
            else:
                if (self.await_reconnect is not None and now - self.await_reconnect >= 3) or (
                    ready and self.previous_service is False
                ):
                    self.failed = None
                self.await_reconnect = None
        self.previous_service = ready
        requested, route, profile, reason, error = self.plan(game)
        self.requested = requested
        if route == "native" and e.mode != "native" and not e.device.status["connected"]:
            self.route = "idle"
            self.reason = "等待蓝牙手柄连接后接管"
            self.error = None
            self.publish()
            return
        target = {"generic": "xinput", "native": "native", "usb": "usb"}.get(route, "steam")
        if route == "generic" and e.device.status.get("xinput_error"):
            self.failed = "Xbox 虚拟手柄不可用，请检查 ViGEmBus"
        if route == "generic" and self.failed and self.failed.startswith("Xbox"):
            target = "steam"
            route = "steam"
            reason = "保留游戏插件和 Steam 输入"
            error = self.failed
        if route == "native" and e.mode == "native":
            state = self.bridge.status()
            if state["active"]:
                self.last_attempt = now
            if state.get("error") and now - self.last_attempt > 6:
                self.failed = "原生桥接中断 · " + str(state["error"])[:120]
                return
        style = self.styles.get(key, "auto") if route == "generic" else "auto"
        if self.applied != (target, profile, style) or e.mode != target:
            try:
                self.last_attempt = now
                self.set_mode(target)
                with e.lock:
                    if e.game_profile != profile or e.game_style != style:
                        e._reset_signals()
                        e.game_profile = profile
                        e.game_style = style
                self.applied = (target, profile, style)
            except (ValueError, RuntimeError, OSError) as exc:
                self.error = str(exc)[:180]
                self.reason = "暂时保留当前模式"
                self.route = "manual"
                if target == "native":
                    self.failed = self.error
                e.log("自动切换失败 · " + self.error)
                self.publish()
                return
            e.log("自动匹配 · " + game["title"] + " · " + NAMES[route])
        self.route = route
        self.reason = reason
        self.error = error
        self.publish()
