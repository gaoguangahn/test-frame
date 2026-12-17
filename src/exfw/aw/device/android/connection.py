"""一台手机的连接上下文，所有能力共用当前后端和设备参数。"""

import logging
from logging import Logger
import time

import adbutils

from ..errors import DeviceUnavailableError
from .backends.adb import AdbBackend
from .backends.uiautomator import UiAutomatorBackend
from .profiles import AndroidProfile
from .profiles.honor import HonorProfile


class AndroidConnection:
    def __init__(self, serial: str, model: str | None = None,
                 logger: Logger | None = None, *, prepare: bool = False,
                 profile: AndroidProfile | None = None):
        self.serial = serial
        self.logger = logger or logging.getLogger("exfw.AndroidDevice")
        self.profile = profile or HonorProfile()
        self.closed = False
        self.adb = AdbBackend(serial)
        self.adb.verify()
        if prepare:
            prepare_connection(self.adb, self.logger)
        try:
            self.ui = UiAutomatorBackend(serial)
            self.width, self.height = self.ui.device.window_size()
        except Exception as error:
            self.adb.close()
            raise ConnectionError(f"ADB 设备连接失败: {serial}, {error}") from error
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

    def replace_ui_device(self, device) -> None:
        self.ensure_open()
        self.ui.replace(device)
        self.width, self.height = device.window_size()
        self.adb.reset()

    def close(self, *, hard_cleanup: bool = False) -> None:
        if self.closed:
            return
        try:
            if hard_cleanup:
                cleanup_connection(self.adb, self.logger)
        finally:
            self.ui.close()
            self.adb.close()
            self.closed = True


def prepare_connection(adb: AdbBackend, logger: Logger) -> None:
    """调用方显式选择的运行资源、亮屏和服务准备流程。"""
    try:
        adb.prepare_resources()
    except (adbutils.AdbError, OSError) as error:
        raise ConnectionError(f"ADB 设备初始化失败: {adb.serial}, {error}") from error
    device = adb.device
    try:
        device.shell("input keyevent 224")
        device.shell("wm dismiss-keyguard")
    except Exception as error:
        logger.warning("唤醒/解锁设备时发生异常: %s, %s", adb.serial, error)
    try:
        device.shell("/data/local/tmp/atx-agent server --stop")
        device.app_stop("com.github.uiautomator")
        device.app_stop("com.github.uiautomator.test")
        device.shell("pkill -9 -f uiautomator")
        device.shell("killall uiautomator || true")
        time.sleep(2.0)
    except Exception as error:
        logger.warning("清理设备服务时发生异常: %s, %s", adb.serial, error)


def cleanup_connection(adb: AdbBackend, logger: Logger) -> None:
    device = adb.device
    try:
        device.shell("/data/local/tmp/atx-agent server --stop")
        time.sleep(0.5)
        device.app_stop("com.github.uiautomator")
        device.app_stop("com.github.uiautomator.test")
        device.shell("pkill -9 -f uiautomator")
        time.sleep(0.5)
    except Exception as error:
        logger.warning("ADB 深度清理失败: %s, %s", adb.serial, error)
