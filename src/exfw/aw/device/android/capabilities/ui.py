"""Android 控件查找与交互；动作失败保留查找条件，输入操作不记录原文。"""
import uiautomator2 as u2

from ...errors import ElementNotFoundError, InvalidArgumentError, OperationError
from ...ui_tree import UiElement, UiTree, build_selector, parse_hierarchy
from .base import AndroidCapability


def _page_element_conditions(conditions):
    """先验证页面条件，避免空条件被 all/空循环判为成功。"""
    checks = []
    for name, value in conditions.items():
        if value is None:
            continue
        items = value if isinstance(value, list) else [value]
        for item in items:
            if not isinstance(item, str) or not item.strip():
                raise ValueError(f"{name} 必须是非空字符串或非空字符串列表")
            checks.append((name, item))
    if not checks:
        raise ValueError("至少传一个有效页面条件")
    return checks


class UiCapability(AndroidCapability):
    """控件交互与 UI 层级查询。"""

    def press(self, key: str | int, meta: int | None = None):
        """发送按键。

        key 接受键名或 Android 数字键码，例如 device.press("enter")。
        数字键码可配合 meta 修饰键掩码。
        """
        return self.device.press(key, meta=meta)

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
        selector = build_selector(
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
        selector = build_selector(**conditions)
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
        """单击目标。

        例如 device.click(text="确定")，或 device.click(obj=node)。
        执行成功仅表示发出点击，页面变化需按业务要求检查。

        obj 接受实时 UIAutomator 对象、UiElement 或 UiNode，静态元素直接点击已选可见区域中心。
        选择器只接受签名列出的字段，最多查找约 1 秒，不接受 timeout。
        未找到且无备用点时抛出 ElementNotFoundError。point=(x, y) 可用像素或屏幕比例
        0 <= v < 1；同时传选择器和 point 时仅在选择器未命中后使用备用点。
        探索回执 script_args.point=[0.75, 0.25] 应写成 point=(0.75, 0.25)；point_1000 仅供 MCP 使用。
        """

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
        """双击目标。

        在同一点连续点击两次，duration 为两次点击间隔秒数。
        例如 device.double_click(point=(0.5, 0.4), duration=0.15)。

        obj 接受实时 UIAutomator 对象、UiElement 或 UiNode，静态元素直接点击已选可见区域中心。
        选择器只接受签名列出的字段，最多查找约 1 秒，不接受 timeout。
        未找到且无备用点时抛出 ElementNotFoundError。point=(x, y) 可用像素或屏幕比例
        0 <= v < 1；同时传选择器和 point 时仅在选择器未命中后使用备用点。
        探索回执 script_args.point=[0.75, 0.25] 应写成 point=(0.75, 0.25)；point_1000 仅供 MCP 使用。
        """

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
        """长按目标。

        按住目标 duration 秒后抬起，例如 device.long_click(text="文件", duration=1.5)。

        obj 接受实时 UIAutomator 对象、UiElement 或 UiNode，静态元素直接点击已选可见区域中心。
        选择器只接受签名列出的字段，最多查找约 1 秒，不接受 timeout。
        未找到且无备用点时抛出 ElementNotFoundError。point=(x, y) 可用像素或屏幕比例
        0 <= v < 1；同时传选择器和 point 时仅在选择器未命中后使用备用点。
        探索回执 script_args.point=[0.75, 0.25] 应写成 point=(0.75, 0.25)；point_1000 仅供 MCP 使用。
        """

        self._perform_click("长按", obj, point, duration,
                            text=text, textMatches=textMatches, resourceId=resourceId,
                            description=description, descriptionMatches=descriptionMatches,
                            className=className)

    def replace_focused_text(self, text: str) -> None:
        """替换当前输入框内容。

        确认输入框已有焦点后调用，用新字符串整体覆盖原内容。
        不经过 shell，也不记录输入原文。
        """
        self.set_text(text, obj=self.device(focused=True))

    def set_text(self, text: str, obj: u2.UiObject | None = None):
        """向指定控件输入文本。

        obj 传 find_element 返回的实时对象。省略时，含中文文本通过聚焦框输入，
        其他文本走 ADB；需要整体替换时优先明确目标。
        例如 field = device.find_element(className="android.widget.EditText", timeout=3)，
        确认 field 非 None 后调用 device.set_text("Magic9", obj=field)。
        """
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
        """导出原始层级。

        返回 XML 字符串，compressed 默认 True，表示压缩层级。
        需要留存原始数据时使用，脚本内筛选节点优先用 get_ui_tree()。
        """
        return self.device.dump_hierarchy(compressed=compressed)

    def get_ui_tree(self, *, compressed: bool = False) -> UiTree:
        """获取页面控件树。

        返回当前界面的静态 UiTree，可多次查找并查询父子关系。
        compressed 默认 False，保留容器层级；True 可压缩层级。页面切换或滚动后重新获取。
        不采集截图和前台信息。
        """
        size = self.connection.refresh_screen_size()
        return UiTree(self.dump_ui_hierarchy(compressed=compressed), size)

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
        """读取扁平元素列表。

        返回列表，每项含 text、desc、bounds、resourceId。
        light=True 仅保留有文字或描述的节点，并省略 resourceId。
        """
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
        """即时检查页面元素。

        至少传一个有效条件，值为字符串或字符串列表；列表中每项都要出现，
        各项可由不同节点满足，返回布尔值。例如 device.check_page_elements(text=["显示", "亮度"])。
        不同字段也逐项检查；要求同一节点满足多个属性时用 find_elements 或 get_ui_tree().find。
        None、空列表不参与检查；没有有效条件或含非字符串、空白项时抛出 InvalidArgumentError。
        需要轮询时使用 PageWaiter.wait_ui。
        """
        try:
            checks = _page_element_conditions(dict(
                text=text, textContains=textContains, description=description,
                descriptionContains=descriptionContains, resourceId=resourceId,
                resourceIdMatches=resourceIdMatches,
            ))
        except ValueError as error:
            raise InvalidArgumentError(str(error)) from error
        for name, item in checks:
            if not self.device(**{name: item}).exists(timeout=0):
                return False

        return True
