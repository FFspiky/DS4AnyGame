"""Restricted native bridge client. Never expose the binding in the HTTP API."""

import hashlib
import json
import re
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .bridge_win import BridgeFailure, WindowsChannel

try:
    from ._setup_hash import SHA256
except ImportError:
    SHA256 = ""

ADDRESS = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
ADMIN = "请在诊断页完成一次管理员授权，之后会自动切换原生桥接。"
MESSAGES = {
    "UNAUTHORIZED": "当前 Windows 用户未获授权，请重新绑定。",
    "NOT_OWNED": "本次控制台未持有此登记，已停止操作。",
    "REVIEW": "登记结果不明确，请先在 vDS 中核对并释放这只手柄。服务只会查询状态。",
    "REJECTED": "vDS 拒绝接管，请检查手柄是否已连接或正在被其他程序使用。",
    "INVALID_REQUEST": "桥接协议不兼容，请更新或修复服务。",
    "BAD_RESPONSE": "桥接服务返回了不兼容的数据，请修复服务。",
    "MISMATCH": "当前手柄与授权手柄不符，请连接原手柄或重新绑定。",
    "MODEL_MISMATCH": "蓝牙设备型号与授权手柄不符，请连接原手柄。",
    "ENUMERATION": "无法读取蓝牙设备信息，请重新连接手柄。",
    "REGISTERED": "手柄已被其他程序登记，请在原程序中释放。",
    "OFFLINE": "vDS 未找到在线的授权手柄，请检查蓝牙连接。",
    "BUSY": "另一控制台正在使用原生桥接，请先退出该控制台。",
    "CLEANUP": "正在恢复上次的手柄连接，请稍候。",
    "SCM_QUERY": "无法读取 Windows 桥接服务状态。",
    "SERVICE_CONFLICT": "服务名称或类型冲突，请核对已安装的桥接组件。",
    "SERVER_ID": "本地管道与 Windows 服务进程不匹配，已拒绝连接。",
    "PIPE_TIMEOUT": "本机桥接服务响应超时，请稍后重试。",
    "PIPE_IO": "本机桥接服务暂时未响应，请稍后重试。",
    "STORAGE": "无法保存桥接回执，请检查服务安装目录和磁盘空间。",
    "DAEMON_ACCESS": "vDS 拒绝了服务的连接，请检查驱动版本。",
    "DAEMON_UNAVAILABLE": "vDS Daemon 未运行，请检查 vdsd 服务。",
    "UNTRUSTED_DAEMON": "vDS 进程或安装路径不符，已拒绝连接。",
    "DAEMON_VERSION": "未验证此 vDS 版本，目前仅支持官方 0.4.0-rc1 x64。",
    "DAEMON_TIMEOUT": "vDS 响应超时，未确认的登记请在 vDS 中核对。",
    "DAEMON_IO": "与 vDS 的连接中断，请检查登记状态。",
    "DAEMON_REPLY": "vDS 回执不完整，已停止接管。",
    "DUPLICATE_ADDRESS": "vDS 返回了重复的手柄记录，已停止接管。",
    "ATTACH_UNCONFIRMED": "未取得有效接管回执，请在 vDS 中核对登记。",
    "DETACH_UNCONFIRMED": "未确认释放，请检查 vDS 登记。",
    "STOPPED": "自动桥接服务未运行，请检查服务或点击修复。",
    "PENDING": "正在维护自动桥接服务，请稍候。",
    "SETUP_MISSING": "未找到自动桥接安装包，请使用完整的发布版。",
    "SETUP_TAMPERED": "安装包校验失败，已取消授权。请使用完整的发布版。",
    "SETUP_LAUNCH": "无法打开自动桥接安装器，请检查 Windows 权限。",
    "SETUP_TIMEOUT": "安装器仍在运行，请稍后核对服务状态。",
    "CANCELLED": "已取消系统授权，保留当前反馈模式。",
}
SETUP_ERRORS = {
    10: "安装需要 Windows 管理员确认。",
    11: "无法识别当前登录用户，请从本机桌面安装。",
    12: "手柄绑定信息无效，请重新连接。",
    13: "未找到匹配的在线 DualSense 蓝牙手柄。",
    14: MESSAGES["REGISTERED"],
    15: "安装目录权限或内容异常，已中止操作。",
    16: "Windows 服务管理器未接受变更，请检查系统权限。",
    17: MESSAGES["SERVICE_CONFLICT"],
    18: "无法限制服务权限，已停止安装。",
    19: "服务未能启动，请检查 vDS 及 Windows 服务状态。",
    20: "上次桥接仍在清理，请检查 vDS 后再试。",
    21: MESSAGES["DAEMON_VERSION"],
    22: "vDS 管理接口未就绪，请检查 vDS Daemon 服务。",
    23: "安装文件正被占用，请关闭其他安装器后重试。",
    24: "未能恢复旧版服务，请在诊断页重新修复。",
    30: "安装未完成，请检查 Windows 服务与安装目录。",
}


def message(code):
    return MESSAGES.get(code, "自动桥接服务不可用，请检查诊断页。")


def setup_path() -> Path:
    if getattr(sys, "frozen", False):
        folder = Path(sys._MEIPASS) / "bridge"
    else:
        folder = Path(__file__).resolve().parents[1] / "build/bridge"
    return folder / "DS4AnyGame.BridgeSetup.exe"


def setup_verified(path):
    if not SHA256 or not path.is_file() or path.is_symlink():
        return False
    try:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == SHA256
    except OSError:
        return False


@dataclass(frozen=True)
class Binding:
    address: str
    profile: str

    def __post_init__(self):
        if (
            not isinstance(self.address, str)
            or not ADDRESS.fullmatch(self.address)
            or self.address in ("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff")
            or self.profile not in ("ds5", "dse")
        ):
            raise BridgeFailure("BAD_RESPONSE")


@dataclass(frozen=True)
class Session:
    pid: int
    pad: Binding


@dataclass(frozen=True)
class Health:
    state: str = "checking"
    installed: bool = False
    error: str | None = None
    session: Session | None = None
    version: str | None = None
    owned: bool = False
    cleanup: bool = False
    busy: bool = False


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BridgeFailure("BAD_RESPONSE")
        result[key] = value
    return result


def decode(data: bytes) -> dict:
    try:
        row = json.loads(data.decode("ascii"), object_pairs_hook=_object)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise BridgeFailure("BAD_RESPONSE") from exc
    if not isinstance(row, dict) or type(row.get("OK")) is not bool:
        raise BridgeFailure("BAD_RESPONSE")
    if not row["OK"]:
        code = row.get("error")
        raise BridgeFailure(code if isinstance(code, str) and code in MESSAGES else "UNAVAILABLE")
    return row


class Broker:
    """Only the monitor and explicit operations touch Windows, never UI polling."""

    def __init__(self, channel=None):
        self.channel = WindowsChannel() if channel is None else channel
        self.installer = setup_path()
        self.setup_ready = setup_verified(self.installer)
        self._health = Health()
        self._io = threading.Lock()
        self._maintenance = threading.Lock()
        self._stop = threading.Event()
        self._changed = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._watch, daemon=True, name="Bridge-status")
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._changed.set()
        if self._thread:
            self._thread.join(2)

    def _watch(self):
        while not self._stop.is_set():
            self.refresh()
            self._changed.wait(2.0)
            self._changed.clear()

    def _query(self):
        pid = self.channel.status()
        if pid is None:
            return Health("uninstalled")
        if not pid:
            return Health("stopped", True, message("STOPPED"))
        row = decode(self.channel.call("S", pid, 1.6))
        version = row.get("version")
        if (
            type(row.get("protocol")) is not int
            or row["protocol"] != 1
            or not isinstance(version, str)
            or not re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}", version)
            or any(type(row.get(k)) is not bool for k in ("busy", "cleanup", "owned"))
        ):
            raise BridgeFailure("BAD_RESPONSE")
        session = Session(pid, Binding(row.get("address"), row.get("profile")))
        state, err = "ready", None
        if row.get("review") is True:
            state, err = "review", message("REVIEW")
        elif row["cleanup"]:
            state, err = "cleanup", message("CLEANUP")
        elif row["busy"]:
            state, err = "busy", message("BUSY")
        elif not self.channel.status("vdsd"):
            state, err = "unreachable", message("DAEMON_UNAVAILABLE")
        return Health(state, True, err, session, version, row["owned"], row["cleanup"], row["busy"])

    def refresh(self):
        with self._io:
            try:
                health = self._query()
            except BridgeFailure as exc:
                state = "incompatible" if exc.code in ("BAD_RESPONSE", "SERVER_ID") else "unreachable"
                health = Health(state, True, message(exc.code))
            except OSError:
                health = Health("unreachable", True, message("PIPE_IO"))
            self._health = health
            return health

    def view(self, pad: Binding | None = None):
        health = self._health
        state, err = health.state, health.error
        match = None
        if pad is not None and health.session:
            match = health.session.pad == pad
            if not match and state == "ready":
                state, err = "mismatch", message("MISMATCH")
        pending = self._maintenance.locked()
        return {
            "state": state,
            "ready": state == "ready" and not pending,
            "installed": health.installed,
            "version": health.version,
            "error": err,
            "review": health.state == "review",
            "setup_ready": self.setup_ready,
            "controller_matches": match,
            "cleanup": health.cleanup,
            "busy": health.busy,
            "pending": pending,
        }

    def begin(self, pad: Binding) -> Session:
        if self._maintenance.locked():
            raise ValueError(message("PENDING"))
        status = self.refresh()
        if status.state != "ready" or not status.session:
            raise ValueError(status.error or ADMIN)
        if status.session.pad != pad:
            raise ValueError(message("MISMATCH"))
        if status.owned:
            raise ValueError(message("REGISTERED"))
        return status.session

    def command(self, session: Session, command: str, *, deadline=None):
        op = {"list-targets": "T", "list": "L", "attach": "A", "detach": "D"}[command]
        cached = self._health
        if op in ("L", "D") and (
            cached.state == "uninstalled"
            or (
                cached.session
                and cached.session.pid != session.pid
                and cached.state == "ready"
                and not cached.owned
            )
        ):
            # A replacement service instance has already run its orphan
            # cleanup. Never send the old session's release to a new owner.
            raise BridgeFailure("NOT_OWNED")
        with self._io:
            timeout = 9.0 if op == "A" else 6.0 if op == "D" else 3.5
            if deadline is not None:
                timeout = min(deadline - time.monotonic(), timeout)
            if timeout <= 0:
                raise BridgeFailure("PIPE_TIMEOUT")
            row = decode(self.channel.call(op, session.pid, timeout))
        if op in ("T", "L") and row == {"OK": True, "empty": True}:
            return []
        if Binding(row.get("address"), row.get("profile")) != session.pad:
            raise BridgeFailure("MISMATCH")
        if op in ("A", "L") and row.get("ports") != []:
            raise BridgeFailure("BAD_RESPONSE")
        if op == "L" and (
            type(row.get("connected")) is not bool
            or not isinstance(row.get("path"), str)
            or type(row.get("managed")) is not bool
        ):
            raise BridgeFailure("BAD_RESPONSE")
        if op == "T" and any(type(row.get(k)) is not bool for k in ("online", "registered")):
            raise BridgeFailure("BAD_RESPONSE")
        return [row]

    def reserve(self, action: str, pad: Binding | None):
        if action not in ("install", "remove") or (action == "install" and pad is None):
            raise ValueError("手柄绑定信息无效")
        if not self.setup_ready:
            raise ValueError(message("SETUP_MISSING"))
        if not self._maintenance.acquire(blocking=False):
            raise ValueError(message("PENDING"))

        def execute():
            try:
                args = ["install", pad.address, pad.profile] if action == "install" else ["remove"]
                result = self.channel.setup(self.installer, SHA256, args)
                if result:
                    raise ValueError(SETUP_ERRORS.get(result, SETUP_ERRORS[30]))
                health = self.refresh()
                if action == "remove":
                    if health.installed:
                        raise ValueError("服务正在移除，请稍后查看状态。")
                    return "自动桥接服务已移除，vDS 驱动保留"
                if health.state != "ready" or not health.session or health.session.pad != pad:
                    raise ValueError(health.error or "安装已完成，等待服务就绪。")
                return "自动桥接已绑定，以后切换游戏无需再次授权"
            except BridgeFailure as exc:
                raise ValueError(message(exc.code)) from exc
            except OSError as exc:
                raise ValueError(message("SETUP_LAUNCH")) from exc
            finally:
                self._maintenance.release()
                self._changed.set()

        return execute
