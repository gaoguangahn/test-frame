"""单设备入口：组合 Android 连接及能力，不包含动态场景和旧接口别名。"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from datetime import datetime
from logging import Logger

import numpy as np
import uiautomator2 as u2

from ..ui_tree import UiElement, UiTree
from ..types import Orientation, Point, TouchSegment
from .capabilities.apps import AppsCapability
from .capabilities.clock import ClockCapability
from .capabilities.display import DisplayCapability
from .capabilities.files import FilesCapability
from .capabilities.gestures import GesturesCapability
from .capabilities.honor_environment import HonorEnvironmentCapability
from .capabilities.navigation import NavigationCapability
from .capabilities.screen import ScreenCapability
from .capabilities.settings import SettingsCapability
from .capabilities.system import SystemCapability
from .capabilities.ui import UiCapability
from .connection import AndroidConnection
from .profiles import AndroidProfile


class AdbDriver:
    def __init__(
        self,
        serial: str,
        model: str | None = None,
        logger: Logger | None = None,
        *,
        profile: AndroidProfile | None = None,
    ):
        self.connection = AndroidConnection(
            serial, model, logger, profile=profile
        )
        self.ui = UiCapability(self.connection)
        self.gestures = GesturesCapability(self.connection)
        self.system = SystemCapability(self.connection)
        self.settings = SettingsCapability(self.connection)
        self.display = DisplayCapability(self.connection, self.settings)
        self.clock = ClockCapability(self.connection, self.settings)
        self.apps = AppsCapability(self.connection)
        self.files = FilesCapability(self.connection)
        self.screen = ScreenCapability(self.connection)
        self.navigation = NavigationCapability(self.connection, self.ui, self.gestures)
        self.environment = HonorEnvironmentCapability(self.connection)

    @classmethod
    def connect(
        cls,
        serial: str,
        model: str | None = None,
        logger: Logger | None = None,
        *,
        profile: AndroidProfile | None = None,
    ) -> AdbDriver:
        return cls(serial, model, logger, profile=profile)

    def reconnect(self) -> None:
        self.connection.reconnect()

    def close(self) -> None:
        if self.connection.closed:
            return
        try:
            self.screen.close()
        finally:
            self.connection.close()

    def __enter__(self) -> AdbDriver:
        self.connection.ensure_open()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    @property
    def serial(self):
        return self.connection.serial

    @property
    def model(self):
        return self.connection.model

    @property
    def width(self):
        return self.connection.refresh_screen_size()[0]

    @property
    def height(self):
        return self.connection.refresh_screen_size()[1]

    @property
    def logger(self):
        return self.connection.logger

    @property
    def device(self):
        return self.connection.device

    def shell_cmd(self, cmd: str, timeout: int = 10) -> str:
        return self.connection.adb.shell(cmd, timeout)

    def adb_cmd(self, cmd: str, timeout: int = 10) -> str:
        return self.connection.adb.command(cmd, timeout)

    def press(self, key: str | int, meta: int | None = None):
        return self.ui.press(key, meta)

    def find_element(
        self,
        *,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
        timeout=1,
    ) -> u2.UiObject | None:
        return self.ui.find_element(
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
            timeout=timeout,
        )

    def click(
        self,
        *,
        obj: u2.UiObject | UiElement | None = None,
        point=None,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
    ):
        return self.ui.click(
            obj=obj,
            point=point,
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
        )

    def double_click(
        self,
        *,
        obj: u2.UiObject | UiElement | None = None,
        point=None,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
        duration=0.1,
    ):
        return self.ui.double_click(
            obj=obj,
            point=point,
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
            duration=duration,
        )

    def long_click(
        self,
        *,
        obj: u2.UiObject | UiElement | None = None,
        point=None,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
        duration=1.0,
    ):
        return self.ui.long_click(
            obj=obj,
            point=point,
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
            duration=duration,
        )

    def replace_focused_text(self, text: str) -> None:
        """替换当前聚焦输入框中的文字。"""
        self.ui.replace_focused_text(text)

    def set_text(self, text: str, obj: u2.UiObject | None = None):
        return self.ui.set_text(text, obj)

    def dump_ui_hierarchy(self, *, compressed: bool = True) -> str:
        return self.ui.dump_ui_hierarchy(compressed=compressed)

    def get_ui_tree(self, *, compressed: bool = False) -> UiTree:
        """读取一份静态控件树，支持多次查找和父子关系查询。"""
        return self.ui.get_ui_tree(compressed=compressed)

    def find_elements(self, **conditions) -> list[UiElement]:
        """按 UIAutomator 选择器批量查询，不等待、不获取层级。"""
        return self.ui.find_elements(**conditions)

    def get_page_elements(self, light: bool = False):
        return self.ui.get_page_elements(light)

    def check_page_elements(
        self,
        text=None,
        textContains=None,
        description=None,
        descriptionContains=None,
        resourceId=None,
        resourceIdMatches=None,
    ):
        return self.ui.check_page_elements(
            text,
            textContains,
            description,
            descriptionContains,
            resourceId,
            resourceIdMatches,
        )

    def slide(
        self,
        *,
        start=None,
        end=None,
        direction=None,
        steps: int = 10,
        times: int = 1,
        interval: float = 1.0,
    ):
        return self.gestures.slide(
            start=start,
            end=end,
            direction=direction,
            steps=steps,
            times=times,
            interval=interval,
        )

    def drag(self, start, end, duration: float):
        return self.gestures.drag(start, end, duration)

    def touch_path(
        self, segments: Sequence[TouchSegment], *, interval: float = 0.01
    ) -> None:
        return self.gestures.touch_path(segments, interval=interval)

    def multi_touch(
        self, paths: Sequence[tuple[Point, Point]], *, duration: float = 0.5
    ) -> None:
        return self.gestures.multi_touch(paths, duration=duration)

    def pinch_in(
        self,
        *,
        center: Point | None = None,
        radius: float | None = None,
        percent: float = 80,
        duration: float = 0.5,
    ) -> None:
        return self.gestures.pinch_in(
            center=center, radius=radius, percent=percent, duration=duration
        )

    def pinch_out(
        self,
        *,
        center: Point | None = None,
        radius: float | None = None,
        percent: float = 80,
        duration: float = 0.5,
    ) -> None:
        return self.gestures.pinch_out(
            center=center, radius=radius, percent=percent, duration=duration
        )

    def home(self, method: str = "key"):
        return self.navigation.home(method)

    def back(self, method: str = "key"):
        return self.navigation.back(method)

    def open_multitask(self, method: str = "key"):
        return self.navigation.open_multitask(method)

    def open_control(self):
        return self.navigation.open_control()

    def open_notification(self, method: str = "key"):
        return self.navigation.open_notification(method)

    def start_app(self, app_name: str, max_pages: int = 6):
        """从桌面按已确认的图标文字或描述启动。"""
        return self.navigation.start_app(app_name, max_pages)

    def start_pkg(self, package_name: str):
        return self.apps.start_pkg(package_name)

    def start_activity(self, package_name: str, activity: str):
        return self.apps.start_activity(package_name, activity)

    def start_intent(self, action: str, *, data: str | None = None,
                     extras: Mapping[str, str | int | bool] | None = None) -> str:
        return self.apps.start_intent(action, data=data, extras=extras)

    def stop_app(self, package_name: str):
        return self.apps.stop_app(package_name)

    def uninstall(self, package_name: str) -> None:
        return self.apps.uninstall(package_name)

    def get_brightness(self) -> int:
        return self.display.get_brightness()

    def set_brightness(self, value: int) -> None:
        return self.display.set_brightness(value)

    def get_auto_brightness(self) -> bool:
        return self.display.get_auto_brightness()

    def set_auto_brightness(self, enabled: bool) -> None:
        return self.display.set_auto_brightness(enabled)

    def get_orientation(self) -> Orientation:
        return self.display.get_orientation()

    def set_orientation(
        self, orientation: Orientation | str, *, timeout: float = 10
    ) -> None:
        return self.display.set_orientation(orientation, timeout=timeout)

    def get_auto_rotation(self) -> bool:
        return self.display.get_auto_rotation()

    def set_auto_rotation(self, enabled: bool) -> None:
        return self.display.set_auto_rotation(enabled)

    def get_datetime(self) -> datetime:
        return self.clock.get_datetime()

    def set_datetime(
        self,
        value: datetime,
        *,
        backend: str = "detector",
        timeout: float = 10,
        tolerance: float = 2,
    ) -> None:
        return self.clock.set_datetime(
            value, backend=backend, timeout=timeout, tolerance=tolerance
        )

    def get_auto_time(self) -> bool:
        return self.clock.get_auto_time()

    def set_auto_time(self, enabled: bool) -> None:
        return self.clock.set_auto_time(enabled)

    def pull_file(self, phone_path: str, local_path: str):
        return self.files.pull_file(phone_path, local_path)

    def push_file(self, local_path: str, phone_path: str):
        return self.files.push_file(local_path, phone_path)

    def delete_files(self, file_paths: list[str]):
        return self.files.delete_files(file_paths)

    def get_screen_size(self) -> tuple[int, int]:
        return self.screen.get_screen_size()

    def screenshot(self, scale_factor: float = 1.0, *, max_side: int | None = None) -> np.ndarray:
        return self.screen.screenshot(scale_factor, max_side=max_side)

    def start_snap(
        self, video_path: str, bit_rate: str = "4M", max_size: int = 1080,
        *, save_log: bool = False,
    ) -> subprocess.Popen:
        return self.screen.start_snap(video_path, bit_rate, max_size, save_log=save_log)

    def stop_snap(self, record_proc: subprocess.Popen, timeout: float = 5):
        return self.screen.stop_snap(record_proc, timeout)

    def recording(
        self,
        video_path: str,
        bit_rate: str = "4M",
        max_size: int = 1080,
        timeout: float = 5,
        *, save_log: bool = False,
    ):
        return self.screen.recording(video_path, bit_rate, max_size, timeout, save_log=save_log)

    def screen_state(self) -> str | None:
        return self.system.screen_state()

    def lock(self):
        return self.system.lock()

    def unlock(self):
        return self.system.unlock()

    def top_activity(self) -> tuple[str | None, str | None]:
        return self.system.top_activity()

    def monotonic_time(self) -> float:
        return self.system.monotonic_time()

    def absolute_time(self) -> float:
        return self.system.absolute_time()

    def get_detail_info(self) -> dict:
        return self.system.get_detail_info()

    def reboot_device(self, reboot_wait: int = 300) -> u2.Device:
        return self.system.reboot_device(reboot_wait)

    def reset_uiautomator_service(self):
        return self.system.reset_uiautomator_service()
