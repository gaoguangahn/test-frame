"""UIAutomator 句柄的建立、替换和释放。"""

import time

import uiautomator2 as u2

from ...errors import DeviceUnavailableError


class UiAutomatorBackend:
    def __init__(self, serial: str):
        self.serial = serial
        self._device = u2.connect(serial)

    @property
    def device(self) -> u2.Device:
        if self._device is None:
            raise DeviceUnavailableError(f"设备实例已关闭: {self.serial}")
        return self._device

    def replace(self, device: u2.Device) -> None:
        self._device = device

    def reconnect(self) -> None:
        self._device = u2.connect(self.serial)

    def close(self) -> None:
        self._device = None


def wait_for_u2_ready(serial: str, timeout: float = 30, interval: int = 3) -> u2.Device:
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            device = u2.connect(serial)
            device.window_size()
            return device
        except Exception as error:
            last_error = error
            time.sleep(interval)
    raise RuntimeError(f"uiautomator2 连接超时: {last_error}")
