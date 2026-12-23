"""Exclusive handoff from the local HID worker to the stock vDS Windows service."""

import ctypes
import json
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import native_usb
from .broker import ADMIN as _ADMIN
from .broker import Binding, BridgeFailure, Session
from .broker import message as bridge_message
from .native_activity import NativeActivity

_PROFILES = {0x0CE6: "ds5", 0x0DF2: "dse"}
_COMMAND_TIMEOUT = 4.0
_REGISTERED = "此手柄已在 vDS 登记，本次未接管。请先在原管理程序中释放手柄。"


class _NoRegistration(RuntimeError):
    """A definitive absence must invalidate our ownership, including on stop."""


def _address(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:[0-9a-fA-F]{12}|(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2})", value
    ):
        raise ValueError("无法确认蓝牙地址，请重新连接同一只 DualSense 手柄")
    value = value.replace(":", "").lower()
    if value in ("000000000000", "ffffffffffff"):
        raise ValueError("蓝牙地址无效，请重新连接手柄")
    return ":".join(value[i : i + 2] for i in range(0, 12, 2))


def _execute(executable, *args, deadline=None):
    timeout = _COMMAND_TIMEOUT
    if deadline is not None:
        timeout = min(timeout, deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError("已超过验证时限")
    try:
        result = subprocess.run(
            [str(executable), *args],
            capture_output=True,
            text=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=0x08000000,
        )
    except subprocess.TimeoutExpired as exc:
        reason = f"{executable.name} {args[0]} 响应超时"
        if args[0] == "attach":
            reason += "，登记结果未知，请在 vDS 中核对。未执行移除。"
        raise RuntimeError(reason) from exc
    except PermissionError as exc:
        raise RuntimeError(_ADMIN) from exc
    except OSError as exc:
        raise RuntimeError(f"无法运行 {executable.name}，请检查原生桥接组件是否安装完整") from exc
    if result.returncode:
        reason = (result.stderr or result.stdout or f"退出码 {result.returncode}").strip()[:240]
        if "access is denied" in reason.lower() or "拒绝访问" in reason:
            raise RuntimeError(_ADMIN)
        if "failed to connect" in reason:
            raise RuntimeError("无法连接 vDS，请检查 vdsd 服务是否已启动及管理员权限")
        raise RuntimeError(f"{executable.name} {args[0]} 失败，{reason}")
    return result.stdout


@dataclass
class _Session:
    address: str | None = None
    pid: int | None = None
    cancel: threading.Event = field(default_factory=threading.Event)
    previous_mode: str | None = None
    audio: bool = False
    before: set[str] = field(default_factory=set)
    endpoint: str | None = None
    monitor: threading.Thread | None = None
    managed: Session | None = None
    activity: NativeActivity = field(default_factory=NativeActivity)

    @property
    def profile(self):
        return _PROFILES.get(self.pid)

    def matches(self, row):
        # rc1 echoes the existing config even when rejecting a duplicate.
        if not isinstance(row.get("profile"), str) or not isinstance(row.get("ports"), list):
            raise ValueError("vDS 登记信息不完整，无法核对手柄归属")
        return (
            _address(row.get("address")) == self.address
            and row["profile"] == self.profile
            and row["ports"] == []
        )


class NativeBridge:
    RELEASE_TIMEOUT = 4.0
    READY_TIMEOUT = 15.0
    RECOVER_TIMEOUT = 10.0
    REMOVE_TIMEOUT = 4.0
    POLL = 0.3
    MONITOR = 1.5

    def __init__(self, engine, root, broker=None):
        self.broker = broker
        self.engine = engine
        self.root = Path(root)
        self.directory = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "vDS"
        self.admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        self.address = None  # Only a positively acknowledged registration belongs to us.
        self.error = None
        self._session = None
        self._state = "idle"
        self._verified_at = 0.0
        # Only _operation spans I/O. A stop request can signal cancellation
        # through _snapshot even while start or the monitor is verifying.
        self._snapshot = threading.Lock()
        self._operation = threading.Lock()

    @property
    def ctl(self):
        return self.directory / "vdsctl.exe"

    def run(self, *args, deadline=None):
        return _execute(self.ctl, *args, deadline=deadline)

    def _rows(self, *args, deadline=None):
        session = self._session
        if session and session.managed:
            try:
                rows = self.broker.command(session.managed, args[0], deadline=deadline)
            except BridgeFailure as exc:
                if exc.code in ("NOT_OWNED",):
                    raise _NoRegistration(bridge_message(exc.code)) from exc
                raise RuntimeError(bridge_message(exc.code)) from exc
            if args[0] == "list" and self.address and rows and not rows[0]["managed"]:
                raise _NoRegistration("服务已不再持有该登记，未执行移除")
            return rows
        text = self.run(*args, deadline=deadline)
        try:
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        except ValueError as exc:
            raise RuntimeError(f"vDS {args[0]} 返回了无效数据") from exc
        for row in rows:
            if not isinstance(row, dict):
                raise RuntimeError(f"vDS {args[0]} 返回了无效数据")
            if row.get("OK") is False:
                error = str(row.get("error", "命令失败"))[:240]
                if error == "address is already registered":
                    raise RuntimeError(_REGISTERED)
                if args[0] == "detach" and error == "address is not registered":
                    raise _NoRegistration(error)
                raise RuntimeError(f"vDS {args[0]} 失败，{error}")
        return rows

    def _find(self, command, session, deadline=None):
        matches = [
            row
            for row in self._rows(command, deadline=deadline)
            if _address(row.get("address")) == session.address
        ]
        if len(matches) > 1:
            raise RuntimeError("vDS 返回了重复的设备地址，无法确认手柄归属")
        return matches[0] if matches else None

    def _publish(self, state, error=None):
        with self._snapshot:
            if state == "active":
                self._verified_at = time.monotonic()
            self._state, self.error = state, error

    def _broker_view(self):
        if not self.broker:
            return {
                "state": "disabled",
                "installed": False,
                "ready": False,
                "setup_ready": False,
                "controller_matches": None,
                "cleanup": False,
                "busy": False,
                "version": None,
                "pending": False,
                "error": None,
            }
        pad = None
        session = self._session
        if session and session.managed:
            pad = session.managed.pad
        else:
            try:
                address, pid = self._physical()
                pad = Binding(address, _PROFILES[pid])
            except (ValueError, BridgeFailure):
                pass
        return self.broker.view(pad)

    def reserve_setup(self, action):
        if not self.broker:
            raise ValueError("当前服务未启用硬件")
        if self._session or self.engine.mode == "native":
            raise ValueError("请先退出原生桥接")
        health = self.broker.view()
        if health["busy"] or health["cleanup"]:
            raise ValueError(health["error"] or "请先释放原生手柄")
        pad = None
        if action == "install":
            if not self.ctl.is_file():
                raise ValueError("请先安装 vDS")
            with self.engine.lock:
                address, pid = self._physical()
            pad = Binding(address, _PROFILES[pid])
        return self.broker.reserve(action, pad)

    def status(self):
        # Never wait for a handoff, a command or a device enumeration here.
        installed = self.ctl.is_file()
        broker = self._broker_view()
        # Production always has a broker. An elevated client must still respect
        # its binding, maintenance lock and recovery state.
        can_bridge = installed and (broker["ready"] if self.broker else self.admin)
        with self._snapshot:
            session = self._session
            state, error = self._state, self.error
            if state == "active":
                if (
                    not self.engine.enabled
                    or self.engine.mode != "native"
                    or self.address is None
                    or session is None
                    or session.cancel.is_set()
                ):
                    state = "stopping"
                elif time.monotonic() - self._verified_at > self.MONITOR + _COMMAND_TIMEOUT:
                    state, error = "reconnecting", "等待 vDS 更新连接状态"
            active = state == "active"
            return {
                "installed": installed,
                "active": active,
                "registered": self.address is not None,
                "admin": self.admin,
                "error": error,
                "state": state,
                "profile": session.profile if session else None,
                "cleanup_pending": state == "cleanup_pending",
                "needs_admin": installed
                and not can_bridge
                and not broker["pending"]
                and (broker["state"] in ("disabled", "mismatch", "uninstalled", "incompatible")),
                "can_bridge": can_bridge,
                "via_service": bool(session and session.managed),
                "activity": session.activity.view() if active and session else None,
                "broker": broker,
            }

    def _physical(self):
        device = self.engine.device
        if (
            not device.status.get("connected")
            or device.status.get("transport") != "Bluetooth"
            or not device.bt
            or device.pid not in _PROFILES
        ):
            raise ValueError("请先通过蓝牙连接 DualSense 或 DualSense Edge 手柄")
        return _address(device.address), device.pid

    def _check_target(self, session):
        target = self._find("list-targets", session)
        if target is None or target.get("online") is not True:
            raise ValueError("vDS 未找到当前在线的蓝牙手柄，请检查蓝牙连接")
        if target.get("registered") is not False:
            raise ValueError(_REGISTERED)
        if target.get("profile", session.profile) != session.profile:
            raise ValueError("vDS 报告的型号与当前蓝牙手柄不符")

    def _check_running(self, session):
        if session.cancel.is_set() or not self.engine.enabled:
            raise ValueError("原生桥接已取消或反馈已暂停")
        if session.previous_mode is not None and self.engine.mode != "native":
            raise ValueError("已切换输入模式")

    def _handoff(self, session):
        self._check_running(session)
        self._check_target(session)
        self._check_running(session)
        if self._find("list", session) is not None:
            raise ValueError(_REGISTERED)
        engine = self.engine
        with engine.lock:
            self._check_running(session)
            if self._physical() != (session.address, session.pid):
                raise ValueError("切换期间蓝牙手柄已变化，请重试")
            session.previous_mode, session.audio = engine.mode, engine.audio_enabled
            # DeviceWorker stops opening HID in this mode. Never overwrite enabled
            # here or on rollback: emergency_stop may run while start is waiting.
            engine.mode = "native"
            engine.audio_enabled = False
            engine.device_released()
        self._publish("releasing")
        deadline = time.monotonic() + self.RELEASE_TIMEOUT
        while not engine.device.released.is_set():
            self._check_running(session)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError("等待释放物理手柄超时，请稍后重试")
            engine.device.released.wait(min(remaining, 0.05))
        self._check_running(session)
        if getattr(engine.device, "handle", None) is not None:
            raise RuntimeError("物理手柄尚未释放，请稍后重试")
        self._check_target(session)
        if (_address(engine.device.address), engine.device.pid) != (session.address, session.pid):
            raise ValueError("释放期间蓝牙手柄已变化，请重试")
        session.before = native_usb.hid_instances(session.pid)
        self._check_running(session)
        self._publish("attaching")
        if session.managed:
            session.activity.arm()
        rows = self._rows("attach", session.address, "--profile", session.profile)
        if (
            len(rows) != 1
            or rows[0].get("OK") is not True
            or rows[0].get("error")
            or not session.matches(rows[0])
        ):
            raise RuntimeError("未收到匹配的 vDS 登记回执，未执行移除，请检查 vDS 登记")
        with self._snapshot:
            self.address = session.address
            self._state = "verifying"

    def _registration(self, session, deadline=None):
        if self.address is None:
            return None
        if self.address != session.address:
            raise RuntimeError("vDS 登记归属不明，未执行移除")
        try:
            row = self._find("list", session, deadline)
        except _NoRegistration:
            row = None
        if row is None or not session.matches(row):
            # An observed removal or replacement permanently ends our ownership.
            with self._snapshot:
                self.address = None
            return None
        return row

    def _probe(self, session, deadline):
        row = self._registration(session, deadline)
        if row is None:
            raise _NoRegistration("vDS 登记已消失或被替换，已放弃接管")
        if row.get("connected") is not True:
            return "等待 vDS 连接蓝牙手柄"
        self._check_running(session)
        output = _execute(self.directory.parent / "USBip/usbip.exe", "port", deadline=deadline)
        port = native_usb.imported_port(output, row.get("path", ""))
        if not port:
            return "等待 vDS 端口导入 USB/IP"
        endpoint = native_usb.new_gamepad(session.pid, port, session.before)
        if not endpoint:
            return "等待对应的新虚拟 USB HID 手柄"
        session.endpoint = endpoint
        session.activity.poll(session.address, row["path"], output)
        return None

    def _verify(self, session, timeout):
        deadline = time.monotonic() + timeout
        reason = None
        while time.monotonic() < deadline:
            self._check_running(session)
            try:
                reason = self._probe(session, deadline)
            except _NoRegistration:
                raise
            except (RuntimeError, OSError, ValueError) as exc:
                reason = str(exc)
            self._check_running(session)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if reason is None:
                self._publish("active")
                return
            self._publish("verifying" if session.monitor is None else "reconnecting", reason)
            session.cancel.wait(min(self.POLL, remaining))
        raise RuntimeError("原生桥接验证超时，" + (reason or "请检查 vDS 和 USB/IP"))

    def start(self):
        with self._operation:
            if self._session:
                if self.status()["active"]:
                    return
                raise ValueError("请先停止上一次原生桥接")
            session = _Session()
            with self._snapshot:
                self._session = session
                self._state, self.error = "checking", None
            try:
                if not self.ctl.is_file():
                    raise ValueError("请先安装原生蓝牙桥接组件")
                if self.broker and self.broker.view()["pending"]:
                    raise ValueError(bridge_message("PENDING"))
                if not self.admin and not self.broker:
                    raise ValueError(_ADMIN)
                with self.engine.lock:
                    if not self.engine.enabled:
                        raise ValueError("请先恢复反馈")
                    session.address, session.pid = self._physical()
                if self.broker:
                    session.managed = self.broker.begin(Binding(session.address, session.profile))
                self._handoff(session)
                self._verify(session, self.READY_TIMEOUT)
                session.monitor = threading.Thread(
                    target=self._watch, args=(session,), name="vDS-monitor", daemon=True
                )
                session.monitor.start()
                self.engine.log("原生桥接已接管 · 请在原生游戏中关闭 Steam Input")
            except Exception as exc:
                self._finish(session, None if session.cancel.is_set() else str(exc))
                raise ValueError(self.error or str(exc)) from exc

    def _watch(self, session):
        while not session.cancel.wait(self.MONITOR):
            with self._operation:
                if session.cancel.is_set() or self._session is not session:
                    return
                try:
                    self._verify(session, self.RECOVER_TIMEOUT)
                except Exception as exc:
                    if session.cancel.is_set():
                        return  # stop() is responsible for cleanup.
                    self._finish(session, str(exc) if self.engine.enabled else None)
                    if self.error:
                        self.engine.log(self.error)
                    return

    def _detach(self, session):
        if self._registration(session) is not None:
            try:
                rows = self._rows("detach", session.address)
                if (
                    len(rows) != 1
                    or rows[0].get("OK") is not True
                    or rows[0].get("error")
                    or _address(rows[0].get("address")) != session.address
                ):
                    raise RuntimeError("vDS 未确认移除登记")
            except _NoRegistration:
                pass  # Already removed elsewhere. Never retry against a replacement.
            with self._snapshot:
                self.address = None
        # vdsd retires the worker asynchronously after acknowledging detach.
        deadline = time.monotonic() + self.REMOVE_TIMEOUT
        while session.endpoint and session.endpoint in native_usb.hid_instances(session.pid):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError("虚拟 USB HID 手柄仍在，等待 vDS 释放")
            time.sleep(min(remaining, 0.1))

    def _finish(self, session, error=None):
        self._publish("stopping", error)
        session.cancel.set()
        try:
            self._detach(session)
        except Exception as exc:
            # Keep DeviceWorker parked until a later stop can safely retry.
            message = f"原生桥接清理未完成，请重试停止。{exc}"
            self._publish("cleanup_pending", f"{error}。{message}" if error else message)
            return
        with self.engine.lock:
            if session.previous_mode is not None and self.engine.mode == "native":
                self.engine.mode = session.previous_mode
                self.engine.audio_enabled = session.audio and self.engine.enabled
                self.engine.device_released()
        with self._snapshot:
            self._session = None
            self._state = "error" if error else "idle"
            self.error = error

    def stop(self):
        with self._snapshot:
            session = self._session
            if session:
                session.cancel.set()
        with self._operation:
            if session is not None and self._session is session:
                self._finish(session)
                if self._session is session:
                    raise RuntimeError(self.error)
        if session and session.monitor and session.monitor.is_alive():
            session.monitor.join()
