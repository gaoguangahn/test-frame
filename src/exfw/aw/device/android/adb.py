"""限定单台 SN 的 ADB 命令和文件传输。"""

import shlex
import subprocess
import time

import adbutils

from ..errors import DeviceUnavailableError, InvalidArgumentError, ShellCommandError


class AdbCommands:
    """绑定单台设备的 ADB 命令与文件操作，无需初始化 UIAutomator。"""

    def __init__(self, serial: str):
        if not serial or not serial.strip():
            raise ValueError("serial 不能为空")
        self._serial = serial
        self._device = None
        self._closed = False

    @property
    def serial(self) -> str:
        return self._serial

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

    def _argv(self, args: list[str]) -> list[str]:
        if self._closed:
            raise DeviceUnavailableError(f"设备实例已关闭: {self.serial}")
        if args[:1] == ["adb"]:
            args = args[1:]
        if args[:2] == ["-s", self.serial]:
            args = args[2:]
        if not args:
            raise InvalidArgumentError("ADB command is empty")
        if args[0].startswith("-"):
            raise InvalidArgumentError("ADB command targets a different device")
        return ["adb", "-s", self.serial, *args]

    def start_process(self, args: list[str], *, stdout, stderr) -> subprocess.Popen:
        """在本机启动绑定当前设备的 ADB 子命令，调用方负责进程的停止和回收。"""
        command = self._argv(args)
        try:
            return subprocess.Popen(command, stdout=stdout, stderr=stderr)
        except OSError as error:
            raise ShellCommandError(f"ADB 启动失败，设备={self.serial}，命令={command[3]}，{error}") from error

    def command(self, cmd: str, timeout: int = 10) -> str:
        command = self._argv(shlex.split(cmd))
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=timeout, check=True)
            return (result.stdout or result.stderr).rstrip()
        except Exception as error:
            raise ShellCommandError(f"ADB 执行失败，设备={self.serial}，命令={command[3]}，超时设置={timeout}s，{type(error).__name__}") from error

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

    def shell_result(self, cmd: str, timeout: float = 10, *, v2: bool = True) -> adbutils.ShellReturn:
        """返回设备端退出码及输出。旧设备回退到 v1 时只有混合输出 output。"""
        if not isinstance(cmd, str) or not cmd.strip():
            raise InvalidArgumentError("Shell command is empty")
        device = self.device
        try:
            if v2:
                return device.shell2(cmd, timeout=timeout, v2=True)
            return device.shell2(cmd, timeout=timeout)
        except Exception as error:
            raise ShellCommandError(f"Shell 执行失败，设备={self.serial}，命令={cmd.split()[0]}，超时设置={timeout}s，{type(error).__name__}") from error

    def shell_checked(self, cmd: str, timeout: float = 10) -> str:
        """检查设备端命令退出码，非零时抛出 ShellCommandError。"""
        result = self.shell_result(cmd, timeout, v2=False)
        if result.returncode != 0:
            raise ShellCommandError(
                f"Shell command `{cmd}` exited with {result.returncode}: {result.output.rstrip()}"
            )
        return result.output.rstrip()

    def stat(self, remote_path: str) -> adbutils.FileInfo:
        return self.device.sync.stat(remote_path)

    def push(self, local_path: str, remote_path: str) -> None:
        self.device.sync.push(local_path, remote_path)

    def pull(self, remote_path: str, local_path: str) -> None:
        self.device.sync.pull(remote_path, local_path, exist_ok=True)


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
