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
    __case_api__ = "self.device"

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
        """建立设备连接。

        独立工具按 serial 序列号连接，profile 可指定厂商配置，返回 AdbDriver。
        可用 with AdbDriver.connect(serial) as device 自动释放资源。
        用例沿用框架注入的 self.device 和会话连接，无需自行连接、重置或关闭。
        """
        return cls(serial, model, logger, profile=profile)

    def reconnect(self) -> None:
        """重新连接设备。

        为当前设备重新建立连接；恢复后重新获取页面对象。
        """
        self.connection.reconnect()

    def close(self) -> None:
        """关闭驱动。

        释放本实例持有的资源，由连接持有者调用；用例连接由会话统一释放。
        """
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
        """设备序列号。

        用于指定采集设备或区分多台手机。
        """
        return self.connection.serial

    @property
    def model(self):
        """设备型号。

        返回当前驱动的型号信息。
        """
        return self.connection.model

    @property
    def width(self):
        """屏幕宽度。

        返回当前宽度像素值；旋转后需成对读取宽高时调用 get_screen_size()。
        """
        return self.connection.refresh_screen_size()[0]

    @property
    def height(self):
        """屏幕高度。

        返回当前高度像素值；成对读取宽高时调用 get_screen_size()。
        """
        return self.connection.refresh_screen_size()[1]

    @property
    def logger(self):
        """驱动日志器。

        返回当前设备绑定的日志对象。
        """
        return self.connection.logger

    @property
    def device(self):
        """底层 UIAutomator 对象。

        仅在接口明确要求时传入，如 PopupDetector.detect_watcher。
        """
        return self.connection.device

    def shell_cmd(self, cmd: str, timeout: int = 10) -> str:
        """执行手机端命令。

        cmd 为设备端 shell 命令，timeout 单位秒；返回命令输出文本。
        例如 device.shell_cmd("getprop ro.product.model")。
        """
        return self.connection.adb.shell(cmd, timeout)

    def adb_cmd(self, cmd: str, timeout: int = 10) -> str:
        """执行主机端 ADB 命令。

        cmd 为当前设备的 adb 子命令，timeout 单位秒；返回输出文本。
        已有专用接口时优先使用专用接口。
        """
        return self.connection.adb.command(cmd, timeout)

    def press(self, key: str | int, meta: int | None = None):
        """发送按键。

        key 接受键名或 Android 数字键码，例如 device.press("enter")。
        数字键码可配合 meta 修饰键掩码。
        """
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
        """等待单个控件。

        等待最多 timeout 秒，多个命中取首个实时 UIAutomator 对象，未命中返回 None。
        需要给指定输入框赋值时使用此实时对象，而非静态 UiElement。
        """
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
        """单击目标。

        例如 device.click(text="确定")，或 device.click(obj=node)。
        执行成功仅表示发出点击，页面变化需按业务要求检查。

        obj 接受实时 UIAutomator 对象、UiElement 或 UiNode，静态元素直接点击已选可见区域中心。
        选择器只接受签名列出的字段，最多查找约 1 秒，不接受 timeout。
        未找到且无备用点时抛出 ElementNotFoundError。point=(x, y) 可用像素或屏幕比例
        0 <= v < 1；同时传选择器和 point 时仅在选择器未命中后使用备用点。
        探索回执 script_args.point=[0.75, 0.25] 应写成 point=(0.75, 0.25)；point_1000 仅供 MCP 使用。
        """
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
        """双击目标。

        在同一点连续点击两次，duration 为两次点击间隔秒数。
        例如 device.double_click(point=(0.5, 0.4), duration=0.15)。

        obj 接受实时 UIAutomator 对象、UiElement 或 UiNode，静态元素直接点击已选可见区域中心。
        选择器只接受签名列出的字段，最多查找约 1 秒，不接受 timeout。
        未找到且无备用点时抛出 ElementNotFoundError。point=(x, y) 可用像素或屏幕比例
        0 <= v < 1；同时传选择器和 point 时仅在选择器未命中后使用备用点。
        探索回执 script_args.point=[0.75, 0.25] 应写成 point=(0.75, 0.25)；point_1000 仅供 MCP 使用。
        """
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
        """长按目标。

        按住目标 duration 秒后抬起，例如 device.long_click(text="文件", duration=1.5)。

        obj 接受实时 UIAutomator 对象、UiElement 或 UiNode，静态元素直接点击已选可见区域中心。
        选择器只接受签名列出的字段，最多查找约 1 秒，不接受 timeout。
        未找到且无备用点时抛出 ElementNotFoundError。point=(x, y) 可用像素或屏幕比例
        0 <= v < 1；同时传选择器和 point 时仅在选择器未命中后使用备用点。
        探索回执 script_args.point=[0.75, 0.25] 应写成 point=(0.75, 0.25)；point_1000 仅供 MCP 使用。
        """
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
        """替换当前输入框内容。

        确认输入框已有焦点后调用，用新字符串整体覆盖原内容。
        不经过 shell，也不记录输入原文。
        """
        self.ui.replace_focused_text(text)

    def set_text(self, text: str, obj: u2.UiObject | None = None):
        """向指定控件输入文本。

        obj 传 find_element 返回的实时对象。省略时，含中文文本通过聚焦框输入，
        其他文本走 ADB；需要整体替换时优先明确目标。
        例如 field = device.find_element(className="android.widget.EditText", timeout=3)，
        确认 field 非 None 后调用 device.set_text("Magic9", obj=field)。
        """
        return self.ui.set_text(text, obj)

    def dump_ui_hierarchy(self, *, compressed: bool = True) -> str:
        """导出原始层级。

        返回 XML 字符串，compressed 默认 True，表示压缩层级。
        需要留存原始数据时使用，脚本内筛选节点优先用 get_ui_tree()。
        """
        return self.ui.dump_ui_hierarchy(compressed=compressed)

    def get_ui_tree(self, *, compressed: bool = False) -> UiTree:
        """获取页面控件树。

        返回当前界面的静态 UiTree，可多次查找并查询父子关系。
        compressed 默认 False，保留容器层级；True 可压缩层级。页面切换或滚动后重新获取。
        不采集截图和前台信息。
        """
        return self.ui.get_ui_tree(compressed=compressed)

    def find_elements(self, **conditions) -> list[UiElement]:
        """批量查询当前控件。

        在设备端按 UIAutomator 选择器筛选，至少传一个条件；不等待、不获取整棵树。
        返回静态 UiElement 列表，无匹配时为空列表，适合按状态筛选。

        同一节点必须满足全部条件：text、description、resourceId、className 精确匹配；
        textContains、descriptionContains 包含匹配；textMatches、descriptionMatches 正则全匹配；
        clickable、enabled、checkable、checked、selected、scrollable 匹配布尔状态。
        查询字段 resourceId、className 对应结果属性 resource_id、class_name。
        不获取 XML，也不逐项读取 info。
        """
        return self.ui.find_elements(**conditions)

    def get_page_elements(self, light: bool = False):
        """读取扁平元素列表。

        返回列表，每项含 text、desc、bounds、resourceId。
        light=True 仅保留有文字或描述的节点，并省略 resourceId。
        """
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
        """即时检查页面元素。

        至少传一个有效条件，值为字符串或字符串列表；列表中每项都要出现，
        各项可由不同节点满足，返回布尔值。例如 device.check_page_elements(text=["显示", "亮度"])。
        需要轮询时使用 PageWaiter.wait_ui。
        """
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
        """按方向或起止点滑动。

        传 direction 或同时传 start 和 end，方向优先。Direction 表示手指方向，
        支持 UP、DOWN、LEFT、RIGHT、DOWN_SLIGHT，从 exfw.aw.device 导入。
        steps 是单次手势步数，times 是正整数次数，interval 是组内间隔秒数，末次后不额外等待。
        起止点可用像素或屏幕比例 0 <= v < 1；像素值按当前屏幕调整。
        例如 device.slide(direction=Direction.UP, times=3)。
        """
        return self.gestures.slide(
            start=start,
            end=end,
            direction=direction,
            steps=steps,
            times=times,
            interval=interval,
        )

    def drag(self, start, end, duration: float):
        """拖动控件。

        从 start 拖到 end，两点可用像素或屏幕比例 0 <= v < 1，duration 为持续秒数。
        例如 device.drag(start=(0.2, 0.5), end=(0.6, 0.5), duration=0.4)。
        """
        return self.gestures.drag(start, end, duration)

    def touch_path(
        self, segments: Sequence[TouchSegment], *, interval: float = 0.01
    ) -> None:
        """单指连续触摸。

        segments 每段为 (起点, 终点, 持续秒数)，使用当前屏幕像素坐标。
        相邻段首尾相接，起终点相同表示停留。全程只按下一次，结束或失败时抬起。
        interval 是目标发送间隔秒数，实际时序受调度和 RPC 延迟影响。
        例如 device.touch_path([((200, 800), (200, 800), 0.8), ((200, 800), (200, 300), 0.5)])。
        时间按单调时钟控制，插值间隔不包含 RPC 延迟，不保证实验室级精确时序。
        """
        return self.gestures.touch_path(segments, interval=interval)

    def multi_touch(
        self, paths: Sequence[tuple[Point, Point]], *, duration: float = 0.5
    ) -> None:
        """双指同步直线移动。

        paths 必须包含两组 (起点, 终点)，使用当前屏幕像素坐标。
        duration 为两指同步移动的秒数；可通过 get_screen_size() 获取当前宽高。
        当前 UIAutomator 后端仅支持两指直线轨迹，不分解为独立单指操作，拒绝任意数量触点和多段轨迹。
        """
        return self.gestures.multi_touch(paths, duration=duration)

    def pinch_in(
        self,
        *,
        center: Point | None = None,
        radius: float | None = None,
        percent: float = 80,
        duration: float = 0.5,
    ) -> None:
        """双指收拢。

        两指从外侧向中心移动，常用于缩小图片，例如 device.pinch_in(percent=80)。

        center 是当前屏幕像素中心点，radius 是外侧半径像素数，省略时按屏幕自动计算。
        percent 取值 (0, 100]，duration 单位秒；当前尺寸可通过 get_screen_size() 获取。
        percent 表示缩小外侧半径的百分比。
        """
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
        """双指展开。

        两指由内向外移动，常用于放大图片，例如 device.pinch_out(center=(500, 600), radius=200)。

        center 是当前屏幕像素中心点，radius 是外侧半径像素数，省略时按屏幕自动计算。
        percent 取值 (0, 100]，duration 单位秒；当前尺寸可通过 get_screen_size() 获取。
        由中心附近展开至 radius，使用 pinch_in 的相反轨迹。
        """
        return self.gestures.pinch_out(
            center=center, radius=radius, percent=percent, duration=duration
        )

    def home(self, method: str = "key"):
        """回到系统桌面。

        发送 Home 操作，应用通常保留在后台。method 默认 key 按键，swipe 改用手势。
        """
        return self.navigation.home(method)

    def back(self, method: str = "key"):
        """返回上一页。

        method 默认 key 按键，swipe 改用手势；实际返回位置取决于应用返回栈。
        """
        return self.navigation.back(method)

    def open_multitask(self, method: str = "key"):
        """打开多任务。

        调出最近任务界面，需要进入应用时再选择对应卡片。method 默认 key，swipe 改用手势。
        """
        return self.navigation.open_multitask(method)

    def open_control(self):
        """展开控制中心。

        按设备配置执行控制中心手势，无需传入方向或坐标。
        """
        return self.navigation.open_control()

    def open_notification(self, method: str = "key"):
        """展开通知栏。

        method 默认 key，通过 UIAutomator 展开；swipe 按设备配置从屏幕顶部下拉。
        """
        return self.navigation.open_notification(method)

    def start_app(self, app_name: str, max_pages: int = 6):
        """按桌面图标启动应用。

        从桌面首页按已确认的实际图标文字或描述查找，max_pages 必须为正整数。
        例如 device.start_app("百度")，找不到时抛出 OperationError。
        启动后若下一步依赖界面就绪，应按业务条件等待。
        """
        return self.navigation.start_app(app_name, max_pages)

    def start_pkg(self, package_name: str):
        """按包名启动应用。

        打开应用默认入口，例如 device.start_pkg("com.android.settings")。
        启动后若下一步依赖界面就绪，应按业务条件等待。
        """
        return self.apps.start_pkg(package_name)

    def start_activity(self, package_name: str, activity: str):
        """打开指定 Activity。

        传包名和相对或完整 Activity 类名，例如 device.start_activity("com.android.settings", ".Settings")。
        启动后若下一步依赖界面就绪，应按业务条件等待。
        """
        return self.apps.start_activity(package_name, activity)

    def start_intent(self, action: str, *, data: str | None = None,
                     extras: Mapping[str, str | int | bool] | None = None) -> str:
        """发送 Intent 打开页面。

        action 为非空 Intent action，可附加 data URI 和 extras 字符串、整数或布尔值映射。
        返回 am start 输出文本，启动错误抛出 OperationError；依赖界面就绪时另行等待。
        """
        return self.apps.start_intent(action, data=data, extras=extras)

    def stop_app(self, package_name: str):
        """停止应用。

        按显式包名强制停止，保留安装和数据，不查询前台或判断桌面。
        """
        return self.apps.stop_app(package_name)

    def uninstall(self, package_name: str) -> None:
        """卸载应用。

        移除指定包，失败抛出 OperationError。仅在用例明确要求卸载时调用。
        """
        return self.apps.uninstall(package_name)

    def get_brightness(self) -> int:
        """读取亮度档位。

        返回系统整数档位，不直接表示亮度百分比、实测 nit 或自动亮度下的实际背光。
        """
        return self.display.get_brightness()

    def set_brightness(self, value: int) -> None:
        """写入亮度档位。

        value 必须为整数，默认范围 0–255，上限由设备 profile.brightness_max 决定。
        不切换自动亮度。临时固定亮度前保存原档位和自动模式，结束时先恢复档位，再恢复自动模式。
        """
        return self.display.set_brightness(value)

    def get_auto_brightness(self) -> bool:
        """读取自动亮度状态。

        返回 True 表示已开启自动亮度。
        """
        return self.display.get_auto_brightness()

    def set_auto_brightness(self, enabled: bool) -> None:
        """切换自动亮度。

        enabled 必须为布尔值，True 开启，False 关闭。临时修改后恢复原设置。
        """
        return self.display.set_auto_brightness(enabled)

    def get_orientation(self) -> Orientation:
        """查询屏幕方向。

        返回默认屏幕相对自然方向的 Orientation 枚举，不依赖 UIAutomator deviceInfo RPC。
        """
        return self.display.get_orientation()

    def set_orientation(
        self, orientation: Orientation | str, *, timeout: float = 10
    ) -> None:
        """锁定屏幕方向。

        Orientation 从 exfw.aw.device 导入，支持 NATURAL、LEFT、UPSIDE_DOWN、RIGHT。
        timeout 为等待生效的正秒数，例如 device.set_orientation(Orientation.LEFT)。
        临时修改前保存方向和自动旋转模式，结束时恢复；软件旋转不能替代实际旋转或折叠设备。
        """
        return self.display.set_orientation(orientation, timeout=timeout)

    def get_auto_rotation(self) -> bool:
        """读取自动旋转状态。

        返回 True 表示允许自动旋转。
        """
        return self.display.get_auto_rotation()

    def set_auto_rotation(self, enabled: bool) -> None:
        """切换自动旋转。

        enabled 必须为布尔值，True 解除锁定，False 锁定当前实际方向。
        临时修改前保存方向和旋转模式，结束时恢复。软件旋转不能替代实际旋转或折叠设备。
        """
        return self.display.set_auto_rotation(enabled)

    def get_datetime(self) -> datetime:
        """读取设备时间。

        返回带时区的 UTC datetime；需要调整查询超时时使用 clock.get_datetime(timeout=秒数)。
        """
        return self.clock.get_datetime()

    def set_datetime(
        self,
        value: datetime,
        *,
        backend: str = "detector",
        timeout: float = 10,
        tolerance: float = 2,
    ) -> None:
        """设置设备日期和时间。

        value 必须为带时区的 datetime，不改变手机时区。timeout 为单条命令超时，
        tolerance 为允许的读回误差，两者均为正有限秒数。
        默认 detector 使用 Android time_detector 手动校时建议；shell 使用 date 命令，
        需要设备进程具有设置时间权限，不自动获取 root，失败不自动切换后端。
        成功后自动校时保持关闭；失败恢复原自动校时设置。调用方负责恢复时间环境：
        原先自动校时的设备可在 finally 中恢复 True，实际重新同步可能有延迟；
        原先手动模式需另存原时间并考虑运行耗时。
        """
        return self.clock.set_datetime(
            value, backend=backend, timeout=timeout, tolerance=tolerance
        )

    def get_auto_time(self) -> bool:
        """查询自动校时状态。

        返回 True 表示已开启网络自动校时。
        """
        return self.clock.get_auto_time()

    def set_auto_time(self, enabled: bool) -> None:
        """切换自动校时。

        enabled 必须为布尔值，True 开启，False 关闭；重新开启后实际同步可能有延迟。
        """
        return self.clock.set_auto_time(enabled)

    def pull_file(self, phone_path: str, local_path: str):
        """从手机拉取文件。

        phone_path 为设备端源路径，local_path 为电脑端目标路径。传输异常附带源和目标路径。
        """
        return self.files.pull_file(phone_path, local_path)

    def push_file(self, local_path: str, phone_path: str):
        """向手机推送文件。

        local_path 为电脑端源路径，phone_path 为设备端目标路径。传输异常附带源和目标路径。
        """
        return self.files.push_file(local_path, phone_path)

    def delete_files(self, file_paths: list[str]):
        """删除设备端文件。

        file_paths 为设备端文件路径列表，空列表不执行操作，不支持目录。仅清理本用例创建的文件。
        """
        return self.files.delete_files(file_paths)

    def get_screen_size(self) -> tuple[int, int]:
        """获取当前屏幕尺寸。

        返回当前方向下的 (宽, 高)，单位像素。
        """
        return self.screen.get_screen_size()

    def screenshot(self, scale_factor: float = 1.0, *, max_side: int | None = None) -> np.ndarray:
        """获取屏幕截图。

        返回 OpenCV BGR 数组，shape[:2] 顺序为高、宽。默认原图。
        max_side 必须为正整数，指定后优先按最长边等比缩小，不放大原图；未指定时可用 scale_factor 缩放。
        缩略图宽高为 w、h，设备宽高为 width、height 时，图中点 (x, y) 可用
        (round(x * width / w), round(y * height / h)) 还原；已还原过的识别结果无需再换算。
        """
        return self.screen.screenshot(scale_factor, max_side=max_side)

    def start_snap(
        self, video_path: str, bit_rate: str = "4M", max_size: int = 1080,
        *, save_log: bool = False,
    ) -> subprocess.Popen:
        """手动启动录屏。

        返回已确认启动的录屏进程，跨代码段录制时保存此进程并在 finally 中调用 stop_snap。

        video_path 为电脑端 .mp4 或 .mkv 路径，bit_rate 指定码率，max_size 限制最长边像素。
        save_log=True 在视频旁保存同名附加 .log 的日志。
        """
        return self.screen.start_snap(video_path, bit_rate, max_size, save_log=save_log)

    def stop_snap(self, record_proc: subprocess.Popen, timeout: float = 5):
        """停止指定录屏。

        record_proc 传 start_snap 返回的本实例录屏进程，建议在 finally 中调用。
        timeout 为正常停止等待的正有限秒数；先发送 Ctrl+C 并等待封装，超时强制清理且报告失败。
        """
        return self.screen.stop_snap(record_proc, timeout)

    def recording(
        self,
        video_path: str,
        bit_rate: str = "4M",
        max_size: int = 1080,
        timeout: float = 5,
        *, save_log: bool = False,
    ):
        """在代码块内录屏。

        用 with device.recording(str(path), save_log=True): 包围待录操作，进入时启动，
        退出时自动停止并等待封装；timeout 为停止等待秒数。
        启动失败或未确认正常结束时检查异常和日志。

        video_path 为电脑端 .mp4 或 .mkv 路径，bit_rate 指定码率，max_size 限制最长边像素。
        save_log=True 在视频旁保存同名附加 .log 的日志。
        """
        return self.screen.recording(video_path, bit_rate, max_size, timeout, save_log=save_log)

    def screen_state(self) -> str | None:
        """查询亮灭屏状态。

        返回 AWAKE、SLEEP 或 None；未知状态不可当作已灭屏。
        """
        return self.system.screen_state()

    def lock(self):
        """灭屏。

        先查询屏幕状态，必要时使屏幕休眠。
        """
        return self.system.lock()

    def unlock(self):
        """唤醒并尝试解锁。

        仅尝试解除普通锁屏，不能输入密码。
        """
        return self.system.unlock()

    def top_activity(self) -> tuple[str | None, str | None]:
        """读取前台页面。

        返回 (包名, 完整 Activity 类名)。解析失败可能为 (None, None)，
        特殊系统窗口可能为 (None, 窗口名)。
        等待页面切换时使用 PageWaiter.wait_activity。
        """
        return self.system.top_activity()

    def monotonic_time(self) -> float:
        """读取单调时间。

        返回设备单调秒数，用于计算经过时长，失败可能返回 0.0。
        可用于与 Trace 对齐。
        """
        return self.system.monotonic_time()

    def absolute_time(self) -> float:
        """读取绝对时间。

        返回设备 Unix 时间戳，单位秒，失败可能返回 0.0。
        可用于与 Logcat 日期对齐。
        """
        return self.system.absolute_time()

    def get_detail_info(self) -> dict:
        """查询设备详情。

        返回包含型号、SDK 等信息的字典。
        """
        return self.system.get_detail_info()

    def reboot_device(self, reboot_wait: int = 300) -> u2.Device:
        """重启设备。

        重启并重新连接，reboot_wait 单位秒；返回新的 UIAutomator 对象，旧页面对象需重新查询。
        """
        return self.system.reboot_device(reboot_wait)

    def reset_uiautomator_service(self):
        """重置自动化服务。

        清理并重启 UIAutomator 服务，仅用于服务异常恢复。
        通过连接后端统一重置服务并验证 UI 请求。
        """
        return self.system.reset_uiautomator_service()
