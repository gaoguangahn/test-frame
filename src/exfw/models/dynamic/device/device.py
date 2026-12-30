"""动态用例的设备入口；借用单设备驱动，统计仅属于当前用例。"""
import uiautomator2 as u2

from exfw.aw.device import AdbDriver, UiElement
from .action_stats import ActionStatsRecorder, record_action
from .launcher import DynamicLauncherMixin
from .scenarios import DynamicScenarioMixin


class DynamicDevice(DynamicLauncherMixin, DynamicScenarioMixin):
    def __init__(self, driver: AdbDriver, stats: ActionStatsRecorder):
        self._driver = driver
        self.action_stats = stats

    def __getattr__(self, name: str):
        """无动态场景语义的公共能力直接交给单设备驱动。"""
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._driver, name)

    @property
    def serial(self):
        """主机序列号。透传 AW 驱动，作为 self.tracer.collect 的设备标识。"""
        return self._driver.serial

    @property
    def model(self):
        """主机型号。透传 AW 驱动的当前型号信息。"""
        return self._driver.model

    @property
    def width(self):
        """主机屏幕宽度，单位像素。透传 AW 驱动。"""
        return self._driver.width

    @property
    def height(self):
        """主机屏幕高度，单位像素。透传 AW 驱动。"""
        return self._driver.height

    @property
    def logger(self):
        """主机日志器。返回主机驱动绑定的日志对象。"""
        return self._driver.logger

    @property
    def device(self):
        """底层 UIAutomator 对象。仅传给明确要求该类型的接口，直接操作会绕过模型动作统计。"""
        return self._driver.device

    @record_action
    def start_pkg(self, package_name: str):
        """按包名启动应用并记录动作。

        指定按包启动时传 package_name，不经过桌面图标查找。底层动作成功后计一次；
        用例无需重复计数。动作计数不会自动生成 Trace。
        """
        return self._driver.start_pkg(package_name)

    @record_action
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
        """单击并记录动作。

        接收 obj 控件、point 坐标或选择器，参数语义同 AdbDriver.click。
        例如 self.device.click(point=(0.75, 0.25))。底层动作成功后计一次；
        不要通过 .ui 或底层 device 绕过统计。动作计数不会自动生成 Trace。
        """
        return self._driver.click(
            obj=obj, point=point, text=text, textMatches=textMatches,
            resourceId=resourceId, description=description,
            descriptionMatches=descriptionMatches, className=className,
        )

    @record_action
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
        """双击并记录动作。

        接收控件、point 或选择器，duration 为两次点击之间的秒数，参数语义同
        AdbDriver.double_click。例如 self.device.double_click(text="图片")。
        成功后按一次双击动作计数，不按两次单击计数；动作计数不会自动生成 Trace。
        """
        return self._driver.double_click(
            obj=obj, point=point, text=text, textMatches=textMatches,
            resourceId=resourceId, description=description,
            descriptionMatches=descriptionMatches, className=className,
            duration=duration,
        )

    @record_action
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
        """长按并记录动作。

        接收控件、point 或选择器，duration 为持续按住的秒数，参数语义同
        AdbDriver.long_click。例如 self.device.long_click(text="文件", duration=1.5)。
        底层动作成功后计一次；动作计数不会自动生成 Trace。
        """
        return self._driver.long_click(
            obj=obj, point=point, text=text, textMatches=textMatches,
            resourceId=resourceId, description=description,
            descriptionMatches=descriptionMatches, className=className,
            duration=duration,
        )

    @record_action
    def home(self, method: str = "key"):
        """返回系统桌面。

        method 默认 key。仅 home(method="swipe") 成功后计一次退出动效，
        默认按键 Home 不计数。动作计数不会自动生成 Trace。
        """
        return self._driver.home(method)

    @record_action
    def open_control(self):
        """打开控制中心并计数。

        调用 self.device.open_control()，手势由设备配置决定。成功后计一次；
        通过 .navigation 调用会绕过模型统计。动作计数不会自动生成 Trace。
        """
        return self._driver.open_control()

    @record_action
    def open_notification(self, method: str = "key"):
        """展开通知栏并计数。

        method 默认 key，手势方式传 method="swipe"。两种方式成功后均计一次；
        通过 .navigation 调用会绕过模型统计。动作计数不会自动生成 Trace。
        """
        return self._driver.open_notification(method)
