"""动态模型的图标启动与桌面图标识别流程。"""
import time
import lxml.etree as etree

from exfw.aw.device.errors import OperationError
from exfw.aw.device.types import Direction
import re
from ..action_stats import record_action


class DynamicLauncherMixin:
    @record_action
    def start_app(self, app_name: str, max_pages: int = 6):
        """回到桌面首页，按图标文字或描述启动应用，最多查找 max_pages 页。app_name 取桌面图标的实际文字或描述，未知时在桌面用 find_elements 核实，勿填包名。"""

        if not app_name.strip() or max_pages < 1:
            raise ValueError("图标名称不能为空，查找页数必须为正")

        # 连续点击两次 home 键，确保进入桌面第一页
        self.press("home")
        time.sleep(0.5)
        self.press("home")
        time.sleep(0.5)

        selectors = [
            {"text": app_name},
            {"description": app_name},
        ]

        for _ in range(max_pages):
            for kwargs in selectors:
                obj = self._driver.find_element(timeout=1, **kwargs)
                if obj is not None:
                    # 内部点击不单独计入测试动作，启动仍按 start_app 统计。
                    self._driver.click(obj=obj)
                    return

            self.home_slide(direction=Direction.LEFT, steps=8)
            time.sleep(0.5)

        raise OperationError(f"{app_name} not found")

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
