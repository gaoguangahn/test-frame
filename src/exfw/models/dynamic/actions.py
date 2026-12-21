"""允许探索时复用的桌面操作。统计只在单次探索动作内有效。"""

from .action_stats import ActionStatsRecorder
from .device import DynamicDevice

SCRIPT_OBJECT = "self.device"
ACTIONS = (
    DynamicDevice.start_app,
    DynamicDevice.swipe,
    DynamicDevice.home_slide,
    DynamicDevice.hiboard_slide,
    DynamicDevice.home_search_slide,
)


def bind(driver):
    return DynamicDevice(driver, ActionStatsRecorder())
