"""Android 控件查找与交互；动作失败保留查找条件，输入操作不记录原文。"""
import uiautomator2 as u2

from ...errors import ElementNotFoundError, InvalidArgumentError, OperationError
from ...ui_tree import UiElement, UiTree, parse_hierarchy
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

    def _perform_click(self, action, obj, point, duration, **conditions):
        if isinstance(obj, UiElement):
            # 已经选定目标，不能再用同名属性重新定位。
            point, obj, conditions = obj.center, None, {}
        selector = self._build_selector(**conditions)
        target = "已传入控件" if obj is not None else ", ".join(
            f"{key}={str(value)[:100]!r}" for key, value in selector.items()
        )
        if obj is None and point is not None:
            target += f" 坐标={point}"
        if not target:
            raise InvalidArgumentError(f"{action}需要控件、选择条件或坐标")
        self.logger.debug("%s %s", action, target)
        timeout = 1
        if obj is None and selector:
            try:
                obj = self.find_element(**selector, timeout=timeout)
            except Exception as exc:
                exc.add_note(f"{action}查找控件异常，{target}")
                raise
        if obj is None and point is None:
            raise ElementNotFoundError(f"{action}失败，等待 {timeout}s 未找到控件，{target}")
        if obj is None and selector:
            self.logger.debug("控件未匹配，使用备用坐标 %s", point)
        try:
            if action == "点击" and obj is not None:
                obj.click()
                return
            x, y = obj.center() if obj is not None else point
            if action == "点击":
                self.device.click(x, y)
            elif action == "双击":
                self.device.double_click(x, y, duration=duration)
            else:
                self.device.long_click(x, y, duration=duration)
        except Exception as exc:
            # 保留底层异常类型，避免破坏断连恢复和调用方已有的异常处理。
            exc.add_note(f"{action}执行异常，{target}")
            raise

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
        """点击一个元素, 支持实时 UiObject、快照 UiElement、selector 或坐标。"""

        self._perform_click("点击", obj, point, None,
                            text=text, textMatches=textMatches, resourceId=resourceId,
                            description=description, descriptionMatches=descriptionMatches,
                            className=className)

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
        """双击某个元素, 支持实时 UiObject、快照 UiElement、selector 或坐标。"""

        self._perform_click("双击", obj, point, duration,
                            text=text, textMatches=textMatches, resourceId=resourceId,
                            description=description, descriptionMatches=descriptionMatches,
                            className=className)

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
        """长按某个元素, 支持实时 UiObject、快照 UiElement、selector 或坐标。"""

        self._perform_click("长按", obj, point, duration,
                            text=text, textMatches=textMatches, resourceId=resourceId,
                            description=description, descriptionMatches=descriptionMatches,
                            className=className)

    def replace_focused_text(self, text: str) -> None:
        """替换聚焦输入框的全部内容，不经过 shell，也不记录输入原文。"""
        self.set_text(text, obj=self.device(focused=True))

    def set_text(self, text: str, obj: u2.UiObject | None = None):
        """输入文本, obj 为 None 时, 在聚焦控件输入或者adb输入"""
        if not isinstance(text, str):
            raise InvalidArgumentError("输入内容必须是字符串")
        self.logger.debug("输入文本，长度=%d", len(text))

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

    def get_ui_tree(self, *, compressed: bool = False) -> UiTree:
        """默认保留完整层级，不采集截图和前台信息。"""
        size = self.connection.refresh_screen_size()
        return UiTree(self.dump_ui_hierarchy(compressed=compressed), size)

    def find_elements(self, **conditions) -> list[UiElement]:
        """一次设备端批量查询，仅返回匹配项，不获取 XML 或逐项读取 info。"""
        selector = {key: value for key, value in conditions.items() if value is not None}
        if not selector:
            raise InvalidArgumentError("请指定控件条件，枚举全屏请用 get_ui_tree().find_all()")
        obj = self.device(**selector)
        # 旧版 uiautomator2 尚未封装 info_list，使用同一个批量 RPC。
        if hasattr(obj, "info_list"):
            infos = obj.info_list()
        else:
            infos = obj.jsonrpc.objInfoOfAllInstances(obj.selector)
        # 页面变化时，设备端可能返回空的匹配项。
        return [
            element for info in infos
            if info and (element := UiElement.from_info(info, selector.get("resourceId", ""))) is not None
        ]

    def get_page_elements(self, light: bool = False):
        """获取页面所有元素"""
        current_page = self.dump_ui_hierarchy()
        if not current_page:
            return []

        root = parse_hierarchy(current_page)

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
