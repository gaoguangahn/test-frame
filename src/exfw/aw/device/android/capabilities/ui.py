import lxml.etree as etree
import uiautomator2 as u2

from ...errors import InvalidArgumentError, OperationError
from .base import AndroidCapability


class UiCapability(AndroidCapability):
    """控件交互与 UI 层级查询。"""

    def press(self, key: str | int, meta: int | None = None):
        """按下设备按键，支持按键名称或 Android 键码。数字键码可带修饰键掩码。"""
        return self.device.press(key, meta=meta)

    def _build_selector(
        self,
        *,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
    ):
        selector = {}
        if text is not None:
            selector["text"] = text
        if textMatches is not None:
            selector["textMatches"] = textMatches
        if resourceId is not None:
            selector["resourceId"] = resourceId
        if description is not None:
            selector["description"] = description
        if descriptionMatches is not None:
            selector["descriptionMatches"] = descriptionMatches
        if className is not None:
            selector["className"] = className
        return selector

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
        selector = self._build_selector(
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
        )

        if selector:
            obj = self.device(**selector)
            if obj.wait(timeout=timeout):
                return obj
            return None

        return None

    def click(
        self,
        *,
        obj: u2.UiObject | None = None,
        point=None,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
    ):
        """点击一个元素, 支持已查找到的 UiObject、selector 或坐标。"""

        if obj is not None:
            obj.click()
            return

        obj = self.find_element(
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
            timeout=1,
        )

        if obj is not None:
            obj.click()
            return

        if point is not None:
            x, y = point
            self.device.click(x, y)
            return

        raise OperationError("click failed")

    def double_click(
        self,
        *,
        obj: u2.UiObject | None = None,
        point=None,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
        duration=0.1,
    ):
        """双击某个元素, 支持已查找到的 UiObject、selector 或坐标。"""

        if obj is not None:
            x, y = obj.center()
            self.device.double_click(x, y, duration=duration)
            return

        obj = self.find_element(
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
            timeout=1,
        )
        if obj is not None:
            x, y = obj.center()
            self.device.double_click(x, y, duration=duration)
            return

        if point is not None:
            x, y = point
            self.device.double_click(x, y, duration=duration)
            return

        raise OperationError("double click failed")

    def long_click(
        self,
        *,
        obj: u2.UiObject | None = None,
        point=None,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
        duration=1.0,
    ):
        """长按某个元素, 支持已查找到的 UiObject、selector 或坐标。"""

        if obj is not None:
            x, y = obj.center()
            self.device.long_click(x, y, duration=duration)
            return

        obj = self.find_element(
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
            timeout=1,
        )
        if obj is not None:
            x, y = obj.center()
            self.device.long_click(x, y, duration=duration)
            return

        if point is not None:
            x, y = point
            self.device.long_click(x, y, duration=duration)
            return

        raise OperationError("long click failed")

    def set_text(self, text: str, obj: u2.UiObject | None = None):
        """输入文本, obj 为 None 时, 在聚焦控件输入或者adb输入"""
        if not isinstance(text, str):
            raise InvalidArgumentError(f"invalid text: {text}")

        if obj is not None:
            obj.set_text(text, timeout=3)
            return

        if any("\u4e00" <= ch <= "\u9fff" for ch in text):
            self.device(focused=True).set_text(text, timeout=3)
        else:
            safe = text.replace(" ", "%s")
            self.device.shell(f"input text {safe}", timeout=3)

    def dump_ui_hierarchy(self, *, compressed: bool = True) -> str:
        """读取 Android UI 层级，保留节点之间的关系。"""
        return self.device.dump_hierarchy(compressed=compressed)

    def get_page_elements(self, light: bool = False):
        """获取页面所有元素"""
        current_page = self.dump_ui_hierarchy()
        if not current_page:
            return []

        root = etree.fromstring(current_page.encode("utf-8"))

        if light:
            xpath_expr = "//*[@text!='' or @content-desc!='']"
            return [
                {
                    "text": el.get("text", ""),
                    "desc": el.get("content-desc", ""),
                    "bounds": el.get("bounds", ""),
                }
                for el in root.xpath(xpath_expr)
            ]

        xpath_expr = "//*[@text!='' or @content-desc!='' or @resource-id!='']"
        return [
            {
                "text": el.get("text", ""),
                "desc": el.get("content-desc", ""),
                "resourceId": el.get("resource-id", ""),
                "bounds": el.get("bounds", ""),
            }
            for el in root.xpath(xpath_expr)
        ]

    def check_page_elements(
        self,
        text=None,
        textContains=None,
        description=None,
        descriptionContains=None,
        resourceId=None,
        resourceIdMatches=None,
    ):
        """检查页面元素是否存在, 可以传入列表，检查多个元素全部满足"""

        def _normalize_to_list(value):
            if value is None:
                return []
            if isinstance(value, list):
                return value
            return [value]

        checks = [
            ("text", text, lambda v: self.device(text=v).exists(timeout=0)),
            (
                "textContains",
                textContains,
                lambda v: self.device(textContains=v).exists(timeout=0),
            ),
            (
                "description",
                description,
                lambda v: self.device(description=v).exists(timeout=0),
            ),
            (
                "descriptionContains",
                descriptionContains,
                lambda v: self.device(descriptionContains=v).exists(timeout=0),
            ),
            (
                "resourceId",
                resourceId,
                lambda v: self.device(resourceId=v).exists(timeout=0),
            ),
            (
                "resourceIdMatches",
                resourceIdMatches,
                lambda v: self.device(resourceIdMatches=v).exists(timeout=0),
            ),
        ]

        for _, value, checker in checks:
            for item in _normalize_to_list(value):
                if not checker(item):
                    return False

        return True
