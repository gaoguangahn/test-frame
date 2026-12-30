"""UIAutomator 连接、服务异常恢复和本实例资源释放。"""

import atexit
from logging import Logger
from pathlib import PurePosixPath
import time

import uiautomator2 as u2
from uiautomator2.exceptions import (
    AccessibilityServiceAlreadyRegisteredError,
    HTTPError,
    LaunchUiAutomationError,
    RPCUnknownError,
    UiAutomationNotConnectedError,
)

from ...errors import DeviceUnavailableError, U2ServiceError
from ..adb import AdbCommands


class UiAutomatorBackend:
    def __init__(self, serial: str, adb: AdbCommands, logger: Logger):
        self.serial = serial
        self.adb = adb
        self.logger = logger
        self._device: u2.Device | None = None
        self._device = self._connect()

    @property
    def device(self) -> u2.Device:
        if self._device is None:
            raise DeviceUnavailableError(f"设备实例已关闭: {self.serial}")
        return self._device

    def _release(self, device: u2.Device | None) -> None:
        if device is None:
            return
        try:
            # u2 只停止该对象持有的进程；复用已有服务时不会杀其他实例的服务。
            device.stop_uiautomator(wait=False)
        except Exception:
            self.logger.warning("停止本实例 UIAutomator 服务失败: %s", self.serial, exc_info=True)
        else:
            atexit.unregister(device.stop_uiautomator)

    def _service_processes(self) -> dict[int, str]:
        """只识别 u2 服务、小黄车和旧 atx-agent，不匹配其他 app_process。"""
        output = self.adb.shell_checked("ps -A -o PID,ARGS")
        services = {}
        for line in output.splitlines():
            fields = line.strip().split(maxsplit=1)
            if len(fields) != 2 or not fields[0].isdigit():
                continue
            command = fields[1]
            args = command.split()
            if not args:
                continue
            if PurePosixPath(args[0]).name == "atx-agent":
                services[int(fields[0])] = "agent"
            elif (PurePosixPath(args[0]).name in ("app_process", "app_process32", "app_process64")
                  and "com.wetest.uia2.Main" in args):
                services[int(fields[0])] = "uiautomator"
            elif args[0].split(":")[0] in ("com.github.uiautomator", "com.github.uiautomator.test"):
                services[int(fields[0])] = args[0].split(":")[0]
        return services

    def _cleanup_services(self, timeout: float = 5) -> None:
        self.adb.verify()
        # 先停止旧守护进程，避免它再次拉起旧 UIAutomator。
        for kind in ("agent", "uiautomator"):
            processes = self._service_processes()
            targets = {pid: service for pid, service in processes.items()
                       if (service == "agent") == (kind == "agent")}
            if not targets:
                continue
            self.logger.warning("清理设备自动化残留进程: %s / %s", self.serial, sorted(targets))
            for package in sorted(set(targets.values()) - {"agent", "uiautomator"}):
                self.adb.shell_checked(f"am force-stop {package}")
            for pid, service in sorted(targets.items()):
                if service in ("agent", "uiautomator"):
                    if self._service_processes().get(pid) == service:
                        self.adb.shell_checked(f"if [ -d /proc/{pid} ]; then kill -9 {pid}; fi")
            deadline = time.monotonic() + timeout
            while any(targets.get(pid) == service for pid, service in self._service_processes().items()):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise U2ServiceError(f"UIAutomator 残留进程未退出: {self.serial} / {sorted(targets)}")
                time.sleep(min(0.1, remaining))

    def _open(self) -> u2.Device:
        device = u2.connect(self.serial)
        try:
            # window_size() 走 ADB，读取控件树才能验证 UIAutomator 的调用链路。
            device.dump_hierarchy(compressed=False)
        except BaseException:
            self._release(device)
            raise
        return device

    def _connect(self) -> u2.Device:
        # u2 自己等待服务启动。按尝试次数限制重试，首次启动超时后仍可再试。
        for attempt in range(2):
            try:
                return self._open()
            except (AccessibilityServiceAlreadyRegisteredError, HTTPError,
                    LaunchUiAutomationError, UiAutomationNotConnectedError, RPCUnknownError) as error:
                message = str(error).casefold()
                registration_conflict = isinstance(error, AccessibilityServiceAlreadyRegisteredError) or (
                    isinstance(error, RPCUnknownError)
                    and "uiautomation" in message and "already registered" in message
                )
                if isinstance(error, RPCUnknownError) and not registration_conflict:
                    raise
                if attempt:
                    raise U2ServiceError(f"UIAutomator 连接两次失败: {self.serial}, {error}") from error
                if registration_conflict:
                    try:
                        self._cleanup_services()
                    except Exception as cleanup_error:
                        raise U2ServiceError(
                            f"UIAutomator 连接失败: {self.serial}, {error}。清理残留服务失败: {cleanup_error}"
                        ) from error
                self.logger.warning("UIAutomator 首次连接失败，准备重试: %s / %s", self.serial, error)
                # 进程退出后，Android 可能还在释放 UIAutomation 注册。
                time.sleep(0.5)

    def reconnect(self) -> None:
        self.close()
        self._device = self._connect()

    def reset(self) -> None:
        """显式重置服务；包括新对象无法持有的残留进程。"""
        self.close()
        self._cleanup_services()
        self._device = self._connect()

    def close(self) -> None:
        device = self._device
        self._device = None
        self._release(device)
