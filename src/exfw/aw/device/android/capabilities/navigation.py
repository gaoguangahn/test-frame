import time

from ...errors import InvalidArgumentError
from ..connection import AndroidConnection
from .base import AndroidCapability
from .gestures import GesturesCapability
from .ui import UiCapability


class NavigationCapability(AndroidCapability):
    """系统导航、控制中心和通知栏的实际设备操作。"""

    def __init__(
        self,
        connection: AndroidConnection,
        ui: UiCapability,
        gestures: GesturesCapability,
    ):
        super().__init__(connection)
        self.ui = ui
        self.gestures = gestures

    def back(self, method: str = "key"):
        """返回，支持 "key" 和 "swipe" 两种方式"""
        if method == "key":
            self.ui.press("back")
        elif method == "swipe":
            mid_y = int(self.height * 0.5)
            mid_x = int(self.width * 0.5)
            self.gestures.slide(start=(0, mid_y), end=(mid_x, mid_y), steps=8)
        else:
            err_msg = f"invalid back method: {method}"
            raise InvalidArgumentError(err_msg)

    def open_multitask(self, method: str = "key"):
        """打开多任务

        Args:
            method (str): 打开多任务的方式, 支持 "key" 和 "swipe"
        """
        if method == "key":
            self.ui.press("recent")
        elif method == "swipe":
            mid_x = int(self.width * 0.5)
            start_y = int(self.height - 1)
            end_y = int(self.height * 0.5)

            self.device.touch.down(mid_x, start_y)
            self.device.touch.move(mid_x, end_y)
            time.sleep(0.3)
            self.device.touch.up(mid_x, end_y)
        else:
            err_msg = f"invalid open_multitask method: {method}"
            raise InvalidArgumentError(err_msg)

    def home(self, method: str = "key"):
        """返回桌面, 支持 "key" 和 "swipe" 两种方式"""
        if method == "key":
            self.ui.press("home")

        elif method == "swipe":
            mid_x = int(self.width * 0.5)
            self.gestures.slide(
                start=(mid_x, self.height - 1),
                end=(mid_x, int(self.height * 0.6)),
                steps=15,
            )

        else:
            err_msg = f"invalid home method: {method}"
            raise InvalidArgumentError(err_msg)

    def open_control(self):
        """下拉打开右上控制中心"""
        x = int(self.width * self.connection.profile.control_x_ratio)
        end_y = int(self.height * self.connection.profile.panel_end_ratio)
        self.gestures.slide(start=(x, 0), end=(x, end_y))

    def open_notification(self, method: str = "key"):
        """打开通知栏, 支持 "key" 和 "swipe" 两种方式"""
        if method == "key":
            self.device.open_notification()
        elif method == "swipe":
            x = int(self.width * self.connection.profile.notification_x_ratio)
            end_y = int(self.height * self.connection.profile.panel_end_ratio)
            self.gestures.slide(start=(x, 0), end=(x, end_y))
        else:
            raise InvalidArgumentError(f"invalid open_notification method: {method}")
