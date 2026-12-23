"""动态用例的设备入口；借用单设备驱动，统计仅属于当前用例。"""
import uiautomator2 as u2

from exfw.aw.device import AdbDriver, UiElement
from ..action_stats import ActionStatsRecorder, record_action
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
        return self._driver.serial

    @property
    def model(self):
        return self._driver.model

    @property
    def width(self):
        return self._driver.width

    @property
    def height(self):
        return self._driver.height

    @property
    def logger(self):
        return self._driver.logger

    @property
    def device(self):
        return self._driver.device

    @record_action
    def start_pkg(self, package_name: str):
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
        return self._driver.long_click(
            obj=obj, point=point, text=text, textMatches=textMatches,
            resourceId=resourceId, description=description,
            descriptionMatches=descriptionMatches, className=className,
            duration=duration,
        )

    @record_action
    def home(self, method: str = "key"):
        return self._driver.home(method)

    @record_action
    def open_control(self):
        return self._driver.open_control()

    @record_action
    def open_notification(self, method: str = "key"):
        return self._driver.open_notification(method)
