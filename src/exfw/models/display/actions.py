"""探索只复用显示页面操作，不创建日志采集器或配置修改服务。"""

from .device import DisplayScenarios

SCRIPT_OBJECT = "self.display"
ACTIONS = (
    DisplayScenarios.open_display_settings,
    DisplayScenarios.set_auto_brightness,
    DisplayScenarios.set_brightness_progress,
)


def bind(driver):
    return DisplayScenarios(driver)
