import asyncio
import json
import os
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from . import VERSION, cs2, elden_build
from .addons import SPECS, Addons
from .broker import Broker
from .diagnostics import shareable
from .engine import Engine
from .game_signals import describe as describe_signals
from .game_signals import identify
from .library import Library
from .local_user import LocalUser
from .login import LoginShortcut
from .native import NativeBridge
from .preview import DURATION, LABELS, preview
from .routing import GameRouter


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool | None = None
    keep_alive: bool | None = None
    strength: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    trigger_strength: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    road_strength: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    fh6_shift_strength: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    fh6_shift_grip: float | None = Field(default=None, ge=0, le=1.5, allow_inf_nan=False)
    fh6_shift_mode: Literal["kick", "adaptive", "pulse", "release"] | None = None
    forza_port: int | None = Field(default=None, ge=1024, le=65535)
    f1_port: int | None = Field(default=None, ge=1024, le=65535)
    profile: (
        Literal["auto", "racing", "mods", "pistol", "bow", "free", "classic", "melee", "pedals"] | None
    ) = None
    audio_enabled: bool | None = None


class Mode(BaseModel):
    mode: Literal["steam", "xinput", "native"]


class NativeSetup(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["install", "remove"]
    start_at_login: bool | None = None


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool


class Routing(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool | None = None
    key: int | None = None
    hud: bool | None = None
    combat: bool | None = None
    observer: bool | None = None
    er_scheme: Literal["adaptive", "blade", "heavy", "bow", "crossbow", "staff", "off"] | None = None
    er_power: Literal["soft", "normal", "strong"] | None = None
    style: Literal["auto", "free", "classic", "pistol", "bow", "melee", "pedals"] | None = None
    route: Literal["auto", "native", "forza", "plugin", "generic", "steam"] | None = None


class EquipmentChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    key: Literal[1245620]
    action: Literal["learn", "cancel", "clear"]
    side: Literal["left", "right"] | None = None
    category: Literal["blade", "heavy", "shield", "bow", "crossbow", "staff"] | None = None


class ClearReception(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    key: int


class AdapterChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    key: int
    action: Literal["install", "remove", "update"]
    offline: bool = False
    include_runtime: bool = False


class LocalGame(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str = Field(min_length=4, max_length=2048)
    title: str = Field(default="", max_length=100)


class RemoveGame(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    key: int


class TestEffect(BaseModel):
    kind: str = Field(max_length=32)


MIME = {
    ".js": "text/javascript",
    ".css": "text/css",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".glb": "model/gltf-binary",
}


def create_app(root, runtime, hardware=True, *, library=None):
    root = Path(root)
    examples = not hardware and library is not None
    if library is None:
        library = Library(runtime)
    addons = Addons(root, runtime)
    engine = Engine(runtime)
    engine.cyberpunk.configure(library.adapter_path("cyberpunk"))
    broker = Broker() if hardware else None
    bridge = NativeBridge(engine, Path(runtime).parent, broker)
    switching = threading.RLock()
    router = GameRouter(engine, library, bridge, switching)
    user = LocalUser() if hardware and os.name == "nt" else None
    login = LoginShortcut.current() if hardware else None
    token = secrets.token_urlsafe(32)
    generation = secrets.token_hex(6)
    closing = threading.Event()

    @asynccontextmanager
    async def lifespan(app):
        if hardware:
            broker.start()
            engine.start()
            router.start()
        try:
            yield
        finally:
            closing.set()
            router.stop()
            try:
                bridge.stop()
            finally:
                if hardware:
                    broker.stop()
                    engine.stop()

    app = FastAPI(
        title="DS4AnyGame", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.engine = engine
    app.state.token = token
    app.state.bridge = bridge
    app.state.library = library
    app.state.router = router

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.headers.get("host", "").lower()
        if host.split(":")[0] not in ("127.0.0.1", "localhost", "testserver"):
            return JSONResponse({"detail": "Local access only"}, 403)
        if user:
            remote = request.client
            address = request.scope.get("server")
            if (
                not remote
                or remote.host != "127.0.0.1"
                or not address
                or not user.allows(address[1], remote.port)
            ):
                return JSONResponse({"detail": "只允许当前 Windows 用户访问控制台"}, 403)
        origin = request.headers.get("origin")
        if origin and origin.lower() != "http://" + host:
            return JSONResponse({"detail": "只允许从本机控制台访问"}, 403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "只允许从本机控制台访问"}, 403)
        # GSI is a dedicated data sink with its own per-install token. It never
        # enters the UI router, accepts browser requests or changes settings.
        if request.method == "POST" and request.scope["raw_path"] == cs2.URL_PATH.encode("ascii"):
            headers = request.headers
            if (
                not hardware
                or os.name != "nt"
                or not engine.cs2_key
                or request.url.query
                or any(
                    h in headers
                    for h in (
                        "origin",
                        "sec-fetch-site",
                        "cookie",
                        "transfer-encoding",
                        "content-encoding",
                    )
                )
                or headers.get("content-type", "").split(";")[0].strip().lower() != "application/json"
            ):
                return Response(status_code=403)
            try:
                size = int(headers.get("content-length", "0"))
            except ValueError:
                return Response(status_code=400)
            if not 0 < size <= cs2.LIMIT:
                return Response(status_code=413)
            key = engine.cs2_key
            body = await request.body()
            if len(body) != size:
                return Response(status_code=400)
            try:
                frame = cs2.parse(body, key)
            except ValueError:
                return Response(status_code=403)
            with engine.lock:
                if key != engine.cs2_key or engine.active_adapter != "cs2":
                    return Response(status_code=403)
                if (
                    engine.enabled
                    and engine.mode not in ("usb", "native")
                    and (engine.game_profile or engine.profile) in ("auto", "mods")
                ):
                    engine.cs2.feed(frame, engine.semantic, time.monotonic())
            return Response(status_code=204)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if not secrets.compare_digest(
                request.headers.get("x-dsany-token", "").encode(), token.encode()
            ):
                return JSONResponse({"detail": "服务已重启，请刷新控制台"}, 403)
            try:
                size = int(request.headers.get("content-length", "0"))
            except ValueError:
                size = 10000
            if size > 8192 or "transfer-encoding" in request.headers:
                return JSONResponse({"detail": "请求过大"}, 413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'nonce-"
            + token
            + "'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        )
        return response

    @app.get("/", response_class=HTMLResponse)
    def index():
        html = (root / "ui/index.html").read_text("utf-8-sig")
        return (
            html.replace("<script>", '<script nonce="__NONCE__">')
            .replace("__NONCE__", token)
            .replace("__TOKEN__", json.dumps(token))
        )

    @app.get("/assets/{name}")
    def asset(name: str):
        path = root / "ui" / name
        if (
            not name.isascii()
            or any(
                c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_."
                for c in name
            )
            or path.suffix not in MIME
            or not path.is_file()
            or path.is_symlink()
        ):
            raise HTTPException(404)
        return FileResponse(path, media_type=MIME[path.suffix])

    @app.get("/api/health")
    def health():
        return {"app": "DS4AnyGame", "version": VERSION, "session": generation}

    @app.get("/api/status")
    def status():
        return {
            **engine.status(),
            "session": generation,
            "native": bridge.status(),
            "login": login.status() if login else None,
            "routing": router.snapshot,
        }

    @app.get("/api/live")
    async def live():
        return engine.live()

    @app.get("/api/stream")
    async def stream():
        async def events():
            since = 0
            while not closing.is_set() and not getattr(
                getattr(app.state, "server", None), "should_exit", False
            ):
                frame = engine.live(since)
                if frame["points"]:
                    since = frame["points"][-1][0]
                yield "data:" + json.dumps(frame, ensure_ascii=False, separators=(",", ":")) + "\n\n"
                await asyncio.sleep(0.033 if frame["connected"] else 0.5)

        return StreamingResponse(events(), media_type="text/event-stream")

    @app.get("/api/library")
    def games():
        with switching:
            records = []
            for game in library.entries():
                key = game["id"]
                kind = game["adapter"] or identify(game)
                addon = addons.describe(kind, library.paths[key]) if kind in SPECS else None
                signals = describe_signals(
                    game, library.paths[key], router.consents, router.combat, router.observer
                )
                if hardware and signals and signals["observer"]:
                    signals["build_hint"] = elden_build.hint(library.paths[key])
                if signals and signals["observer"]:
                    signals["er_scheme"], signals["er_power"] = router.er_pad
                records.append(
                    {
                        **game,
                        "rule": router.rules.get(key, "auto"),
                        "style": router.styles.get(key, "auto"),
                        "addon": addon,
                        "addon_kind": kind if addon else None,
                        "signals": signals,
                    }
                )
            result = {"games": records, "revision": library.revision}
            if examples:
                result["examples"] = True
            return result

    @app.post("/api/routing")
    def configure_routing(s: Routing):
        try:
            router.configure(
                s.enabled, s.key, s.route, s.style, s.hud, s.combat, s.observer, s.er_scheme, s.er_power
            )
        except (ValueError, RuntimeError, OSError) as e:
            raise HTTPException(409, str(e)) from e
        return status()

    @app.post("/api/equipment")
    def equipment(s: EquipmentChange):
        try:
            with switching:
                engine.configure_equipment(s.action, s.side, s.category)
        except (ValueError, OSError) as e:
            detail = str(e) if isinstance(e, ValueError) else "无法保存本机装备记录"
            raise HTTPException(409, detail) from e
        return status()

    @app.post("/api/reception/clear")
    def clear_reception(s: ClearReception):
        with switching:
            if not identify(library.items.get(s.key)):
                raise HTTPException(409, "该游戏没有可清空的接收记录")
            engine.clear_reception(s.key)
        return status()

    @app.get("/api/library/{key}/{asset_name}")
    def cover(key: int, asset_name: str):
        if asset_name not in ("cover", "hero"):
            raise HTTPException(404)
        path = (library.heroes if asset_name == "hero" else library.covers).get(key)
        if not path or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, media_type="image/jpeg")

    def scan():
        library.refresh()
        engine.cyberpunk.configure(library.adapter_path("cyberpunk", router.current))
        router.publish()
        router.changed.set()
        return games()

    @app.post("/api/library/refresh")
    def refresh():
        with switching:
            return scan()

    @app.post("/api/library/adapter")
    def change_adapter(s: AdapterChange):
        if not hardware:
            raise HTTPException(409, "预览模式不能安装插件")
        try:
            with switching:
                game = library.items.get(s.key)
                kind = game and (game["adapter"] or identify(game))
                if kind not in SPECS:
                    raise ValueError("没有可管理的游戏插件")
                if router.current == s.key:
                    raise ValueError("请先退出当前游戏")
                message = addons.apply(
                    kind,
                    library.paths[s.key],
                    s.action,
                    offline=s.offline,
                    include_runtime=s.include_runtime,
                )
                return {**scan(), "message": message}
        except (ValueError, OSError, RuntimeError) as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/api/library/add")
    def add_game(s: LocalGame):
        try:
            with switching:
                key = library.local.add(s.path, s.title, library)
                return {**scan(), "selected": key}
        except (ValueError, RuntimeError, OSError) as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/api/library/remove")
    def remove_game(s: RemoveGame):
        try:
            with switching:
                if not library.items.get(s.key, {}).get("custom"):
                    raise ValueError("只能移除手动添加的游戏")
                if router.current == s.key:
                    raise ValueError("请先退出当前游戏")
                if s.key in router.rules or s.key in router.styles:
                    router.configure(key=s.key, route="auto", style="auto")
                library.local.remove(s.key)
                return scan()
        except (ValueError, RuntimeError, OSError) as e:
            raise HTTPException(409, str(e)) from e

    @app.get("/api/previews")
    def patterns():
        mode, strength = engine.fh6_shift_mode, engine.fh6_shift_strength

        def pattern(kind):
            frames = [
                preview(
                    kind,
                    i / 60,
                    shift_mode=mode,
                    shift_strength=strength,
                    shift_grip=engine.fh6_shift_grip,
                )
                for i in range(round(DURATION * 60))
            ]
            return [
                [round(f.amplitude_l * 100), round(f.amplitude_r * 100), f.left[0], f.right[0]]
                for f in frames
            ]

        return [{"id": kind, "name": name, "frames": pattern(kind)} for kind, name in LABELS.items()]

    @app.post("/api/settings")
    def settings(s: Settings):
        try:
            with switching:
                values = s.model_dump(exclude_none=True)
                if engine.mode == "native" and values.get("enabled") is False:
                    bridge.stop()
                    engine.mode = "steam"
                engine.configure(values)
                if "profile" in values:
                    router.manual_override()
                router.changed.set()
        except (ValueError, OSError, RuntimeError) as e:
            raise HTTPException(409, str(e)) from e
        return status()

    @app.post("/api/mode")
    def mode(s: Mode):
        try:
            router.choose_mode(s.mode)
        except (ValueError, RuntimeError, OSError) as e:
            raise HTTPException(409, str(e)) from e
        return status()

    @app.post("/api/test")
    def test(s: TestEffect):
        try:
            engine.test_effect(s.kind)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return {"ok": True, "duration": DURATION}

    @app.post("/api/test/cancel")
    def cancel_test():
        engine.cancel_test()
        return {"ok": True}

    @app.post("/api/stop")
    def stop():
        engine.emergency_stop(persist=True)
        with switching:
            if engine.mode == "native":
                try:
                    bridge.stop()
                    engine.mode = "steam"
                except Exception as e:
                    raise HTTPException(409, str(e)) from e
        return {"ok": True}

    @app.post("/api/login")
    def login_start(s: Login):
        if not login:
            raise HTTPException(409, "请使用普通权限启动便携版后设置登录启动")
        try:
            login.set(s.enabled)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return status()

    @app.post("/api/native/setup")
    def native_setup(s: NativeSetup):
        if not hardware:
            raise HTTPException(409, "当前服务未启用硬件")
        try:
            with switching:
                if closing.is_set() or router.current is not None:
                    raise ValueError("请先退出正在运行的游戏")
                perform = bridge.reserve_setup(s.action)
            # Windows may wait for a person to confirm UAC. Keep telemetry,
            # the emergency stop and the UI responsive throughout.
            result = perform()
            if login and (s.start_at_login is not None or s.action == "remove"):
                try:
                    login.set(bool(s.start_at_login and s.action == "install"))
                except ValueError as exc:
                    result += "。登录启动项未更改，" + str(exc)
            engine.log(result)
            return {"message": result}
        except (ValueError, RuntimeError, OSError) as exc:
            raise HTTPException(409, str(exc)) from exc
        finally:
            router.changed.set()

    @app.get("/api/diagnostics")
    def diagnostics():
        return JSONResponse(
            shareable(status()),
            headers={"Content-Disposition": 'attachment; filename="DS4AnyGame-diagnostics.json"'},
        )

    @app.post("/api/quit")
    def quit_app():
        closing.set()
        engine.emergency_stop()
        if hasattr(app.state, "server"):
            app.state.server.should_exit = True
        return {"ok": True, "pid": os.getpid()}

    return app
