"""动态模型的图标启动与桌面图标识别流程。"""
import re
from typing import TYPE_CHECKING

import lxml.etree as etree

from .action_stats import record_action

if TYPE_CHECKING:
    from exfw.aw.device import AdbDriver
    from .scenarios import DynamicScenarioMixin


class DynamicLauncherMixin:
    if TYPE_CHECKING:
        _driver: AdbDriver
        home_slide = DynamicScenarioMixin.home_slide

    @record_action
    def start_app(self, app_name: str, max_pages: int = 6):
        """从桌面启动应用并记录翻页。

        app_name 为桌面图标名称，max_pages 为最多查找页数，启动参数语义同
        NavigationCapability.start_app。例如 self.device.start_app("百度")。
        内部翻页走 home_slide，翻页和启动分别统计，无需手工补滑动或重复计数。
        启动成功后计一次 start_app；动作计数不会自动生成 Trace。
        """
        return self._driver.navigation.start_app(app_name, max_pages, slide_page=self.home_slide)

    def find_page_icons(self, desktop_package: str) -> dict:
        """读取当前桌面图标。

        调用前应位于桌面。传桌面包名 desktop_package，返回当前桌面页图标名称到
        像素中心坐标的字典。缺少边界的值可能为 None；文本图标缺少中心坐标时会被跳过。
        """

        page_apps = {}
        ui_info_str = self._driver.dump_ui_hierarchy(compressed=True)
        if not ui_info_str:
            return page_apps

        root = etree.fromstring(ui_info_str.encode("utf-8"))

        nodes = root.xpath(
            f"//*[@package='{desktop_package}' and @long-clickable='true' and ((string-length("
            "@content-desc)>=0 and string-length(@content-desc)<10) or (string-length(@text)>=0 and string-length("
            "@text)<10))]"
        )

        for node in nodes:
            text = node.attrib.get("text", "")
            desc = node.attrib.get("content-desc", "")
            if "条通知" in desc:
                desc = desc.split(" ")[0].strip()
            bounds = node.attrib.get("bounds", "")
            center = self._icon_center(bounds) if bounds else None

            # first: text, else: desc
            if text:
                if center:
                    page_apps[text] = center
            elif desc:
                page_apps[desc] = center
        return page_apps


    @staticmethod
    def _icon_center(bounds: str) -> tuple[int, int]:
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", bounds))
        return (x1 + x2) // 2, (y1 + y2) // 2
