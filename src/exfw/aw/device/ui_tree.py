"""Android 单次页面快照。复用原始层级，查询和读取属性不再访问设备。"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from lxml import etree

from .errors import InvalidArgumentError

_BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
Bounds = tuple[int, int, int, int]


def parse_hierarchy(xml: str) -> etree._Element:
    """设备未返回内容时提供空树，异常格式保留解析错误。"""
    if not xml or not xml.strip():
        return etree.Element("hierarchy")
    root = etree.fromstring(xml.encode("utf-8"))
    if root.tag != "hierarchy":
        raise ValueError("Android UI 层级缺少 hierarchy 根节点")
    return root


def visible_bounds(node: etree._Element, size: tuple[int, int]) -> Bounds | None:
    match = _BOUNDS.fullmatch(node.get("bounds", ""))
    if match is None or node.get("visible-to-user") == "false":
        return None
    left, top, right, bottom = map(int, match.groups())
    left, top = max(0, left), max(0, top)
    right, bottom = min(size[0], right), min(size[1], bottom)
    return (left, top, right, bottom) if left < right and top < bottom else None


def build_selector(*, text=None, textMatches=None, resourceId=None, description=None,
                   descriptionMatches=None, className=None) -> dict[str, str]:
    """保留传给 Android 查找和点击的原始选择器，忽略未提供的条件。"""
    fields = dict(text=text, textMatches=textMatches, resourceId=resourceId, description=description,
                  descriptionMatches=descriptionMatches, className=className)
    return {key: value for key, value in fields.items() if value is not None}


def node_matcher(
    *, text=None, textContains=None, textMatches=None,
    description=None, descriptionContains=None, descriptionMatches=None,
    resourceId=None, className=None, clickable=None, enabled=None,
    checked=None, checkable=None, selected=None, scrollable=None,
) -> Callable[[UiElement], bool]:
    """为一轮 UI 树查询预编译同一节点上的全部条件。"""
    exact = {
        "text": text, "description": description, "resource_id": resourceId,
        "class_name": className, "clickable": clickable, "enabled": enabled,
        "checked": checked, "checkable": checkable, "selected": selected,
        "scrollable": scrollable,
    }
    exact = {k: v for k, v in exact.items() if v is not None}
    text_re = re.compile(textMatches) if textMatches is not None else None
    desc_re = re.compile(descriptionMatches) if descriptionMatches is not None else None

    def matches(node: UiElement) -> bool:
        return (all(getattr(node, k) == v for k, v in exact.items())
                and (textContains is None or textContains in node.text)
                and (descriptionContains is None or descriptionContains in node.description)
                and (text_re is None or text_re.fullmatch(node.text) is not None)
                and (desc_re is None or desc_re.fullmatch(node.description) is not None))

    return matches


class _Scope:
    """树和容器使用同一套条件，按 XML 顺序搜索可见后代。"""

    __case_api__ = "tree"

    def __init__(self, element: etree._Element, size: tuple[int, int]):
        self._element = element
        self._size = size

    def find(self, **conditions) -> UiNode | None:
        """查找首个匹配节点。

        树和节点均可调用；节点上仅查可见后代，按 XML 顺序返回首个 UiNode，未找到返回 None。
        例如 tree.find(text="自动亮度")，有同名项时先缩小范围。

        同一节点必须满足全部条件：text、description、resourceId、className 精确匹配；
        textContains、descriptionContains 包含匹配；textMatches、descriptionMatches 正则全匹配；
        clickable、enabled、checkable、checked、selected、scrollable 匹配布尔状态。
        查询字段 resourceId、className 对应结果属性 resource_id、class_name。
        """
        return next(self._matches(**conditions), None)

    def find_all(self, **conditions) -> list[UiNode]:
        """获取全部匹配节点。

        返回静态 UiNode 列表；树和节点均可调用，节点上仅查可见后代，无参数枚举范围内节点。
        例如先 titles = tree.find_all(text="自动亮度")，确认标题唯一后取 titles[0].parent，
        再用 parent.find_all(className="android.widget.Switch", checkable=True) 找到同行唯一开关。
        页面切换或滚动后需重新获取树。

        同一节点必须满足全部条件：text、description、resourceId、className 精确匹配；
        textContains、descriptionContains 包含匹配；textMatches、descriptionMatches 正则全匹配；
        clickable、enabled、checkable、checked、selected、scrollable 匹配布尔状态。
        查询字段 resourceId、className 对应结果属性 resource_id、class_name。
        """
        return list(self._matches(**conditions))

    def _matches(self, **conditions):
        matches = node_matcher(**conditions)
        for child in self._element.iterdescendants("node"):
            node = UiNode(child, self._size)
            if node.bounds is not None and matches(node):
                yield node


class UiTree(_Scope):
    """当前页面的完整层级，切换页面或滚动后重新获取。"""

    def __init__(self, xml: str, size: tuple[int, int]):
        super().__init__(parse_hierarchy(xml), size)


@dataclass(eq=False)
class UiElement:
    """一次查询得到的属性和可见区域，不持有设备或父子关系。"""

    __case_api__ = "node"

    bounds: Bounds | None
    text: str
    description: str
    resource_id: str
    class_name: str
    clickable: bool
    enabled: bool
    checkable: bool
    checked: bool
    selected: bool
    scrollable: bool

    @staticmethod
    def from_info(info: dict, resource_id: str = "") -> UiElement | None:
        """从属性字典构造元素。

        将已有 UIAutomator 信息字典转换为 UiElement，复用可见边界避免逐个查询坐标；
        缺少有效边界时返回 None。已有 XML 可用 UiTree(xml, size=(width, height))。
        UiElement、UiTree 均从 exfw.aw.device 导入。
        """
        rect = info.get("visibleBounds") or info.get("bounds")
        if not rect:
            return None
        left, top, right, bottom = (rect[k] for k in ("left", "top", "right", "bottom"))
        if left >= right or top >= bottom:
            return None
        return UiElement(
            bounds=(left, top, right, bottom),
            text="" if info.get("password") else info.get("text") or "",
            description=info.get("contentDescription") or "",
            resource_id=info.get("resourceName") or resource_id,
            class_name=info.get("className") or "",
            clickable=bool(info.get("clickable")), enabled=bool(info.get("enabled")),
            checkable=bool(info.get("checkable")), checked=bool(info.get("checked")),
            selected=bool(info.get("selected")), scrollable=bool(info.get("scrollable")),
        )

    @property
    def width(self) -> int:
        """元素宽度。

        返回可见区域宽度，单位像素；无可见区域时返回 0。
        """
        return self.bounds[2] - self.bounds[0] if self.bounds else 0

    @property
    def height(self) -> int:
        """元素高度。

        返回可见区域高度，单位像素；无可见区域时返回 0。
        """
        return self.bounds[3] - self.bounds[1] if self.bounds else 0

    @property
    def center(self) -> tuple[int, int]:
        """元素中心点。

        返回屏幕内可见区域的像素坐标 (x, y)，无可见区域时抛出 InvalidArgumentError。
        直接点击已有元素可用 device.click(obj=node)，无需自行计算中心。
        """
        if self.bounds is None:
            raise InvalidArgumentError("控件无可见区域，无法计算点击坐标")
        return self.bounds[0] + self.width // 2, self.bounds[1] + self.height // 2


class UiNode(UiElement, _Scope):
    """完整树中的静态节点，父容器可能没有可点击的区域。"""

    __case_api__ = "node"

    def __init__(self, element: etree._Element, size: tuple[int, int]):
        _Scope.__init__(self, element, size)
        super().__init__(
            bounds=visible_bounds(element, size),
            text="" if element.get("password") == "true" else element.get("text", ""),
            description=element.get("content-desc", ""),
            resource_id=element.get("resource-id", ""),
            class_name=element.get("class", ""),
            clickable=element.get("clickable") == "true", enabled=element.get("enabled") == "true",
            checkable=element.get("checkable") == "true", checked=element.get("checked") == "true",
            selected=element.get("selected") == "true", scrollable=element.get("scrollable") == "true",
        )

    @property
    def parent(self) -> UiNode | None:
        """直接父节点。

        返回上一级 UiNode 容器，无父节点时返回 None。
        """
        parent = self._element.getparent()
        return UiNode(parent, self._size) if parent is not None and parent.tag == "node" else None

    @property
    def children(self) -> list[UiNode]:
        """直接子节点。

        返回下一层 UiNode 列表，递归查询后代使用 find_all。
        """
        return [UiNode(child, self._size) for child in self._element.iterchildren("node")]
