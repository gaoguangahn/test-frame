"""Android 单次页面快照。复用原始层级，查询和读取属性不再访问设备。"""

from __future__ import annotations

import re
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


class _Scope:
    """树和容器使用同一套条件，按 XML 顺序搜索可见后代。"""

    def __init__(self, element: etree._Element, size: tuple[int, int]):
        self._element = element
        self._size = size

    def find(self, **conditions) -> UiNode | None:
        """返回首个匹配的后代，未找到返回 None。"""
        return next(self._matches(**conditions), None)

    def find_all(self, **conditions) -> list[UiNode]:
        return list(self._matches(**conditions))

    def _matches(
        self, *, text=None, textContains=None, textMatches=None,
        description=None, descriptionContains=None, descriptionMatches=None,
        resourceId=None, className=None, clickable=None, enabled=None,
        checked=None, checkable=None, selected=None, scrollable=None,
    ):
        exact = {
            "text": text, "description": description, "resource_id": resourceId,
            "class_name": className, "clickable": clickable, "enabled": enabled,
            "checked": checked, "checkable": checkable, "selected": selected,
            "scrollable": scrollable,
        }
        exact = {k: v for k, v in exact.items() if v is not None}
        text_re = re.compile(textMatches) if textMatches is not None else None
        desc_re = re.compile(descriptionMatches) if descriptionMatches is not None else None
        for child in self._element.iterdescendants("node"):
            node = UiNode(child, self._size)
            if node.bounds is None or any(getattr(node, k) != v for k, v in exact.items()):
                continue
            if textContains is not None and textContains not in node.text:
                continue
            if descriptionContains is not None and descriptionContains not in node.description:
                continue
            if text_re and not text_re.fullmatch(node.text):
                continue
            if desc_re and not desc_re.fullmatch(node.description):
                continue
            yield node


class UiTree(_Scope):
    """当前页面的完整层级，切换页面或滚动后重新获取。"""

    def __init__(self, xml: str, size: tuple[int, int]):
        super().__init__(parse_hierarchy(xml), size)


@dataclass(eq=False)
class UiElement:
    """一次查询得到的属性和可见区域，不持有设备或父子关系。"""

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
        """使用 UIAutomator 已返回的可见边界，避免逐个查询坐标。"""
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
        return self.bounds[2] - self.bounds[0] if self.bounds else 0

    @property
    def height(self) -> int:
        return self.bounds[3] - self.bounds[1] if self.bounds else 0

    @property
    def center(self) -> tuple[int, int]:
        """屏幕内可见区域的中心像素。"""
        if self.bounds is None:
            raise InvalidArgumentError("控件无可见区域，无法计算点击坐标")
        return self.bounds[0] + self.width // 2, self.bounds[1] + self.height // 2


class UiNode(UiElement, _Scope):
    """完整树中的静态节点，父容器可能没有可点击的区域。"""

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
        parent = self._element.getparent()
        return UiNode(parent, self._size) if parent is not None and parent.tag == "node" else None

    @property
    def children(self) -> list[UiNode]:
        return [UiNode(child, self._size) for child in self._element.iterchildren("node")]
