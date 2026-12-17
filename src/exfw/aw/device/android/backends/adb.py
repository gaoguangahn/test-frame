"""限定单台 SN 的 ADB 命令、文件传输和运行资源准备。"""

from pathlib import Path
import shlex
import subprocess
import time

import adbutils

from ...errors import DeviceUnavailableError, InvalidArgumentError, ShellCommandError


class AdbBackend:
    def __init__(self, serial: str):
        if not serial:
            raise ValueError("serial 不能为空")
        self.serial = serial
        self._device = None
        self._closed = False

    @property
    def device(self):
        if self._closed:
            raise DeviceUnavailableError(f"设备实例已关闭: {self.serial}")
        if self._device is None:
            self._device = adbutils.adb.device(self.serial)
        return self._device

    def verify(self) -> None:
        try:
            state = self.device.get_state()
        except (adbutils.AdbError, OSError) as error:
            raise ConnectionError(f"ADB 设备不可用: {self.serial}, {error}") from error
        if state != "device":
            raise ConnectionError(f"ADB 设备不可用: {self.serial}, 当前状态为 {state}")

    def reset(self) -> None:
        self._device = None

    def close(self) -> None:
        self._device = None
        self._closed = True

    def command(self, cmd: str, timeout: int = 10) -> str:
        if self._closed:
            raise DeviceUnavailableError(f"设备实例已关闭: {self.serial}")
        cmd = cmd.strip()
        if cmd.startswith("adb "):
            cmd = cmd[4:].strip()
        if not cmd:
            raise InvalidArgumentError("ADB command is empty")
        arguments = shlex.split(cmd)
        indices = [index for index, value in enumerate(arguments) if value == "-s"]
        if indices:
            if (len(indices) != 1 or indices[0] + 1 >= len(arguments)
                    or arguments[indices[0] + 1] != self.serial):
                raise InvalidArgumentError("ADB command targets a different device")
            command = ["adb"] + arguments
        else:
            command = ["adb", "-s", self.serial] + arguments
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=timeout, check=True)
            return (result.stdout or result.stderr).rstrip()
        except Exception as error:
            raise ShellCommandError(f"ADB 执行失败，设备={self.serial}，命令={cmd.split()[0]}，超时设置={timeout}s，{type(error).__name__}") from error

    def shell(self, cmd: str, timeout: int = 10) -> str:
        cmd = cmd.strip()
        if cmd.startswith("adb shell "):
            cmd = cmd[10:].strip()
        elif cmd.startswith("shell "):
            cmd = cmd[6:].strip()
        if not cmd:
            raise InvalidArgumentError("Shell command is empty")
        device = self.device
        try:
            return device.shell(cmd, timeout=timeout).rstrip()
        except Exception as error:
            raise ShellCommandError(f"Shell 执行失败，设备={self.serial}，命令={cmd.split()[0]}，超时设置={timeout}s，{type(error).__name__}") from error

    def push(self, local_path: str, remote_path: str) -> None:
        self.device.sync.push(local_path, remote_path)

    def shell_checked(self, cmd: str, timeout: float = 10) -> str:
        """执行能力内部的命令，检查退出码；保留 shell() 的原有行为。"""
        if not isinstance(cmd, str) or not cmd.strip():
            raise InvalidArgumentError("Shell command is empty")
        device = self.device
        try:
            result = device.shell2(cmd, timeout=timeout)
        except Exception as error:
            raise ShellCommandError(f"Shell 执行失败，设备={self.serial}，命令={cmd.split()[0]}，超时设置={timeout}s，{type(error).__name__}") from error
        if result.returncode != 0:
            raise ShellCommandError(
                f"Shell command `{cmd}` exited with {result.returncode}: {result.output.rstrip()}"
            )
        return result.output.rstrip()

    def pull(self, remote_path: str, local_path: str) -> None:
        self.device.sync.pull(remote_path, local_path, exist_ok=True)

    def prepare_resources(self) -> None:
        resources = Path(__file__).resolve().parents[1] / "resources"
        device = self.device
        for apk, package in (
            ("app-uiautomator.apk", "com.github.uiautomator"),
            ("app-uiautomator-test.apk", "com.github.uiautomator.test"),
        ):
            if device.app_info(package) is None:
                device.install(resources / apk)
                time.sleep(0.1)
        agent = "/data/local/tmp/atx-agent"
        device.sync.push(resources / "atx-agent", agent)
        time.sleep(0.2)
        device.shell(f"chmod 755 {agent}")
        time.sleep(0.2)


def wait_for_device_online(serial: str, timeout: float = 180, interval: int = 3) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if adbutils.adb.device(serial).get_state() == "device":
                return True
        except (adbutils.AdbError, OSError):
            pass
        time.sleep(interval)
    return False
