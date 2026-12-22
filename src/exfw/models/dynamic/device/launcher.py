"""动态模型的图标启动与桌面图标识别流程。"""
import re

import lxml.etree as etree

from ..action_stats import record_action


class DynamicLauncherMixin:
    @record_action
    def start_app(self, app_name: str, max_pages: int = 6):
        """从桌面按图标启动，并保留启动和桌面翻页统计。"""
        return self._driver.navigation.start_app(app_name, max_pages, slide_page=self.home_slide)

    def find_page_icons(self, desktop_package: str) -> dict:
        """获取桌面所有应用图标信息, 请保证在桌面"""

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
