import time
from collections.abc import Callable

from ...errors import InvalidArgumentError, OperationError
from ...types import Direction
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

    def start_app(self, app_name: str, max_pages: int = 6, *, slide_page: Callable | None = None):
        """按桌面图标启动。

        从桌面首页按已确认的实际图标文字或描述查找，max_pages 必须为正整数。
        例如 device.start_app("百度")，找不到时抛出 OperationError。
        启动后若下一步依赖界面就绪，应按业务条件等待。
        slide_page 可传需要计数的场景翻页回调，省略时使用普通滑动。
        """
        if not isinstance(app_name, str) or not app_name.strip():
            raise InvalidArgumentError("图标名称不能为空")
        if type(max_pages) is not int or max_pages < 1:
            raise InvalidArgumentError("查找页数必须为正整数")

        for _ in range(2):
            self.home()
            time.sleep(0.5)

        slide = self.gestures.slide if slide_page is None else slide_page
        for page in range(1, max_pages + 1):
            for selector in ({"text": app_name}, {"description": app_name}):
                icon = self.ui.find_element(timeout=1, **selector)
                if icon is not None:
                    self.ui.click(obj=icon)
                    return

            if page < max_pages:
                slide(direction=Direction.LEFT, steps=8)
                time.sleep(0.5)

        raise OperationError(f"{app_name} not found")

    def back(self, method: str = "key"):
        """返回上一页。

        method 默认 key 按键，swipe 改用手势；实际返回位置取决于应用返回栈。
        """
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
        """打开多任务。

        调出最近任务界面，需要进入应用时再选择对应卡片。method 默认 key，swipe 改用手势。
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
        """回到系统桌面。

        发送 Home 操作，应用通常保留在后台。method 默认 key 按键，swipe 改用手势。
        """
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
        """展开控制中心。

        按设备配置执行控制中心手势，无需传入方向或坐标。
        """
        x = int(self.width * self.connection.profile.control_x_ratio)
        end_y = int(self.height * self.connection.profile.panel_end_ratio)
        self.gestures.slide(start=(x, 0), end=(x, end_y))

    def open_notification(self, method: str = "key"):
        """展开通知栏。

        method 默认 key，通过 UIAutomator 展开；swipe 按设备配置从屏幕顶部下拉。
        """
        if method == "key":
            self.device.open_notification()
        elif method == "swipe":
            x = int(self.width * self.connection.profile.notification_x_ratio)
            end_y = int(self.height * self.connection.profile.panel_end_ratio)
            self.gestures.slide(start=(x, 0), end=(x, end_y))
        else:
            raise InvalidArgumentError(f"invalid open_notification method: {method}")
