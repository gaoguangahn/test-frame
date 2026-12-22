"""一台手机的连接上下文，所有能力共用当前后端和设备参数。"""

import logging
from logging import Logger

from ..errors import DeviceUnavailableError
from .backends.adb import AdbBackend
from .backends.uiautomator import UiAutomatorBackend
from .profiles import AndroidProfile
from .profiles.honor import HonorProfile


class AndroidConnection:
    def __init__(self, serial: str, model: str | None = None,
                 logger: Logger | None = None, *,
                 profile: AndroidProfile | None = None):
        self.serial = serial
        self.logger = logger or logging.getLogger("exfw.AndroidDevice")
        self.profile = profile or HonorProfile()
        self.closed = False
        self.adb = AdbBackend(serial)
        self.ui: UiAutomatorBackend | None = None
        try:
            self.adb.verify()
            self.ui = UiAutomatorBackend(serial, self.adb, self.logger)
            self.width, self.height = self.ui.device.window_size()
        except BaseException as error:
            self.close()
            if isinstance(error, Exception):
                raise ConnectionError(f"设备连接失败: {serial}, {error}") from error
            raise
        self.model = model or self._query_model()

    def _query_model(self) -> str:
        try:
            return self.adb.shell("getprop ro.product.model").strip() or self.serial
        except Exception:
            self.logger.warning("获取设备型号失败，使用 serial: %s", self.serial, exc_info=True)
            return self.serial

    def ensure_open(self) -> None:
        if self.closed:
            raise DeviceUnavailableError(f"设备实例已关闭: {self.serial}")

    @property
    def device(self):
        self.ensure_open()
        return self.ui.device

    def reconnect(self) -> None:
        self.ensure_open()
        self.adb.reset()
        self.adb.verify()
        self.ui.reconnect()
        self.width, self.height = self.ui.device.window_size()

    def refresh_screen_size(self) -> tuple[int, int]:
        """同步当前显示坐标尺寸，覆盖旋转、分辨率和内外屏变化。"""
        self.width, self.height = self.device.window_size()
        return self.width, self.height

    def reset_uiautomator_service(self) -> None:
        self.ensure_open()
        self.ui.reset()
        self.refresh_screen_size()

    def close(self) -> None:
        if self.closed:
            return
        try:
            if self.ui is not None:
                self.ui.close()
        finally:
            self.adb.close()
            self.closed = True
