"""DS4AnyGame process entry point. Bind before starting or owning any hardware."""

import argparse
import json
import logging
import os
import re
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dsany import VERSION


def local_client(url, timeout=1.3):
    # Loopback traffic and the one-time UI token never go through the OS proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def body(path, token=None):
        request = urllib.request.Request(url + path)
        if token:
            request.data = b"{}"
            request.add_header("X-DSAny-Token", token)
            request.add_header("Content-Type", "application/json")
        with opener.open(request, timeout=timeout) as response:
            return response.read(128 * 1024).decode("utf-8")

    return body


def reserve(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", port))
        return sock
    except OSError:
        sock.close()
        raise


def acquire(port, url, restart, no_browser):
    # Reserve a TCP socket before the HID thread starts. A second click can
    # open the existing UI, but can never create another owner at this port.
    try:
        return reserve(port)
    except OSError:
        pass
    read = local_client(url)
    for _ in range(40):
        try:
            health = json.loads(read("/api/health"))
            if not isinstance(health, dict) or health.get("app") != "DS4AnyGame":
                raise ValueError("该端口未运行 DS4AnyGame")
            break
        except OSError:
            try:
                return reserve(port)
            except OSError:
                time.sleep(0.1)
    else:
        raise RuntimeError("无法连接已有实例或占用控制台端口")
    if not restart:
        if not no_browser:
            webbrowser.open(url)
        return None
    match = re.search(r'window\.DSANY_TOKEN=("[A-Za-z0-9_-]+")', read("/"))
    if not match:
        raise RuntimeError("无法验证现有控制台")
    reply = json.loads(read("/api/quit", json.loads(match[1])))
    if not reply.get("ok"):
        raise RuntimeError("已有服务未能完整退出")
    # Uvicorn stops listening before shutting down its application objects.
    # Wait for the old process to finish releasing any native session.
    previous = reply.get("pid")
    if os.name == "nt" and type(previous) is int and previous > 0 and previous != os.getpid():
        from ctypes import c_void_p, windll

        k = windll.kernel32
        k.OpenProcess.restype = c_void_p
        h = k.OpenProcess(0x00100000, False, previous)  # SYNCHRONIZE only
        if h:
            try:
                if k.WaitForSingleObject(c_void_p(h), 20_000) == 258:
                    raise RuntimeError("等待上一次会话退出超时")
            finally:
                k.CloseHandle(c_void_p(h))
    for _ in range(140):
        try:
            return reserve(port)
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("已有服务仍占用端口")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=26760)
    parser.add_argument("--restart", action="store_true")
    parser.add_argument(
        "--native",
        action="store_true",
        help="Activate native mode once a Bluetooth controller is ready",
    )
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("invalid port")
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    base = (
        Path(sys.executable).parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent
    )
    url = f"http://127.0.0.1:{args.port}"
    sock = acquire(args.port, url, args.restart, args.no_browser)
    if sock is None:
        return
    runtime = base / "runtime"
    runtime.mkdir(exist_ok=True)
    handler = RotatingFileHandler(
        runtime / "DS4AnyGame.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO, handlers=[handler], format="%(asctime)s %(name)s %(levelname)s %(message)s"
    )
    import uvicorn

    from dsany.server import create_app

    app = create_app(root, runtime)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=args.port,
        log_config=None,
        access_log=False,
        timeout_graceful_shutdown=5,
        proxy_headers=False,
        ws="none",
    )
    server = uvicorn.Server(config)
    app.state.server = server

    def ready():
        for _ in range(150):
            if server.started:
                break
            time.sleep(0.1)
        if not server.started:
            return
        if not args.no_browser:
            webbrowser.open(url)
        if args.native:
            engine = app.state.engine
            for _ in range(80):
                if engine.stop_event.is_set():
                    return
                if engine.device.status["connected"] or engine.mode == "native":
                    break
                time.sleep(0.1)
            try:
                app.state.router.choose_mode("native")
            except (OSError, ValueError, RuntimeError) as e:
                engine.log("原生模式未接管 · " + str(e))

    if not args.no_browser or args.native:
        threading.Thread(target=ready, daemon=True, name="Console-ready").start()
    try:
        server.run(sockets=[sock])
    finally:
        sock.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logging.exception("DS4AnyGame startup failed")
        if os.name == "nt" and "--no-browser" not in sys.argv:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, str(e), "DS4AnyGame", 0x10)
        else:
            raise
