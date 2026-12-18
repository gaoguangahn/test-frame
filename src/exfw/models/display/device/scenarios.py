"""组合现有设备操作处理显示设置页面，不包裹全部 AdbDriver 接口。"""

import logging
import math
import re
import time
import xml.etree.ElementTree as ET

from exfw.aw.device.errors import InvalidArgumentError, OperationError, ShellCommandError


_logger = logging.getLogger(__name__)


class DisplayScenarios:
    def __init__(self, device):
        self.device = device

    @staticmethod
    def _attempts(max_swipes: int) -> None:
        if type(max_swipes) is not int or max_swipes < 0:
            raise InvalidArgumentError("max_swipes must be a nonnegative integer")

    def _scroll(self) -> None:
        width, height = self.device.get_screen_size()
        self.device.slide(start=(width // 2, int(height * 0.75)),
                          end=(width // 2, int(height * 0.3)), interval=0)

    @staticmethod
    def _is_display_page(activity: str | None, root: ET.Element, labels: tuple[str, ...]) -> bool:
        # 首页也有“显示和亮度”这一行。通用 Activity 还需有显示页特征，不能只认标题。
        texts = {node.get("text") for node in root.iter("node")}
        title = bool(texts.intersection(labels))
        brightness = bool(texts.intersection({
            "亮度", "自动调节", "自动调节亮度", "自动亮度", "亮度级别",
            "Brightness", "Brightness level", "Adaptive brightness", "Automatic brightness",
        }))
        if activity == "com.android.settings.Settings$DisplaySettingsActivity":
            return title or brightness
        return title and brightness

    def _wait_display_page(self, labels: tuple[str, ...]) -> None:
        deadline = time.monotonic() + 3
        while True:
            package, activity = self.device.top_activity()
            if package == "com.android.settings" and self._is_display_page(activity, self._tree(), labels):
                return
            if time.monotonic() >= deadline:
                raise OperationError(f"未确认进入显示设置，当前前台为 {package}/{activity}")
            time.sleep(0.2)

    def _stable_entry(self, labels: tuple[str, ...]) -> str | None:
        # 等待设置列表停止移动。连续两次匹配同一行后，点击时仍按文本重新定位。
        previous = None
        deadline = time.monotonic() + 3
        while True:
            package, activity = self.device.top_activity()
            if package == "com.android.settings":
                root = self._tree()
                if self._is_display_page(activity, root, labels):
                    raise OperationError("当前已在显示页，无法确认从设置列表点击入口")
                rows = [(node.get("text"), self._bounds(node)) for node in root.iter("node")
                        if node.get("text") in labels]
                if len(rows) > 1:
                    raise OperationError(f"显示设置入口不唯一，需缩小 labels 范围：{rows}")
                # 没有命中时也要等列表稳定，避免在动效中多滑一屏。
                visible = [(n.get("text"), n.get("bounds")) for n in root.iter("node") if n.get("text")]
                current = (activity, rows or visible)
                if visible and previous == current:
                    return rows[0][0] if rows else None
                previous = current
            else:
                previous = None
            if time.monotonic() >= deadline:
                raise OperationError(f"未获得稳定的设置列表，当前前台为 {package}/{activity}")
            time.sleep(0.25)

    def open_display_settings(
        self, *, labels: tuple[str, ...] = ("显示和亮度", "显示", "Display & brightness", "Display"),
        max_swipes: int = 10, via_ui: bool = False,
    ) -> None:
        """直达并确认显示页，直达不可用时从设置列表进入。测试列表入口时传 via_ui=True。
        labels 为备选标题，max_swipes 为查找时上滑次数上限。
        """
        self._attempts(max_swipes)
        if type(via_ui) is not bool:
            raise InvalidArgumentError("via_ui must be boolean")
        if not labels or isinstance(labels, str) or any(not isinstance(label, str) or not label for label in labels):
            raise InvalidArgumentError("labels must be a nonempty sequence of page names")
        if not via_ui:
            try:
                self.device.start_intent("android.settings.DISPLAY_SETTINGS")
                self._wait_display_page(labels)
                return
            except (OperationError, ShellCommandError) as error:
                _logger.info("无法直达显示设置，改从设置列表进入。%s", error)

        self.device.start_pkg("com.android.settings")
        for attempt in range(max_swipes + 1):
            label = self._stable_entry(labels)
            if label is not None:
                self.device.click(text=label)
                self._wait_display_page(labels)
                return
            if attempt < max_swipes:
                self._scroll()
        raise OperationError(f"display settings page not found after {max_swipes} swipes")

    @staticmethod
    def _bounds(node: ET.Element) -> tuple[int, int, int, int]:
        match = re.fullmatch(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", node.get("bounds", ""))
        if match is None:
            raise OperationError("UI node has invalid bounds")
        left, top, right, bottom = map(int, match.groups())
        if right <= left or bottom <= top:
            raise OperationError("UI node has empty bounds")
        return left, top, right, bottom

    def _tree(self) -> ET.Element:
        try:
            return ET.fromstring(self.device.dump_ui_hierarchy(compressed=False))
        except ET.ParseError as error:
            raise OperationError("invalid display UI hierarchy") from error

    def set_brightness_progress(self, progress: float, *, resource_id: str | None = None, inset: int = 10) -> None:
        """点击亮度条并改变设备亮度。progress 为 0～1，inset 为滑轨两端内缩像素。"""
        if (isinstance(progress, bool) or not isinstance(progress, (int, float))
                or not math.isfinite(progress) or not 0 <= progress <= 1):
            raise InvalidArgumentError("progress must be a finite number between 0 and 1")
        if type(inset) is not int or inset < 0:
            raise InvalidArgumentError("inset must be a nonnegative integer")
        if resource_id is not None and (not isinstance(resource_id, str) or not resource_id):
            raise InvalidArgumentError("resource_id must be a nonempty string")
        bars = [node for node in self._tree().iter("node")
                if node.get("class", "").endswith("SeekBar")
                and (resource_id is None or node.get("resource-id") == resource_id)]
        if len(bars) != 1:
            raise OperationError(f"expected one brightness SeekBar, found {len(bars)}; specify resource_id")
        left, top, right, bottom = self._bounds(bars[0])
        if right - left <= 2 * inset:
            raise InvalidArgumentError("inset leaves no usable SeekBar track")
        x = round(left + inset + (right - left - 2 * inset) * progress)
        self.device.click(point=(x, (top + bottom) // 2))

    def _auto_switch(self, labels, resource_id):
        root = self._tree()
        switches = lambda node: [child for child in node.iter("node") if
                                child.get("class", "").endswith(("Switch", "CheckBox", "ToggleButton"))]
        if resource_id:
            candidates = [node for node in switches(root) if node.get("resource-id") == resource_id]
        else:
            parents = {child: parent for parent in root.iter() for child in parent}
            candidates = []
            for node in root.iter("node"):
                if node.get("text") not in labels:
                    continue
                current = node
                while current in parents:
                    current = parents[current]
                    found = switches(current)
                    if found:
                        if len(found) == 1:
                            candidates.append(found[0])
                        break
            candidates = list(dict.fromkeys(candidates))
        if len(candidates) > 1:
            raise OperationError("ambiguous automatic brightness switch; specify resource_id")
        return candidates[0] if candidates else None

    def set_auto_brightness(
        self, enabled: bool, *, resource_id: str | None = None,
        labels: tuple[str, ...] = ("自动调节", "自动调节亮度", "自动亮度", "Automatic brightness", "Adaptive brightness"),
        max_swipes: int = 5, timeout: float = 5,
    ) -> None:
        """更改自动亮度并确认开关状态。需先进入显示设置，修改会保留在设备上。"""
        self._attempts(max_swipes)
        if type(enabled) is not bool:
            raise InvalidArgumentError("enabled must be boolean")
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                or not math.isfinite(timeout) or timeout <= 0):
            raise InvalidArgumentError("timeout must be a positive finite number")
        if resource_id is not None and (not isinstance(resource_id, str) or not resource_id):
            raise InvalidArgumentError("resource_id must be a nonempty string")
        for attempt in range(max_swipes + 1):
            node = self._auto_switch(labels, resource_id)
            if node is not None:
                break
            if attempt < max_swipes:
                self._scroll()
        if node is None:
            raise OperationError("automatic brightness switch not found")
        checked = node.get("checked")
        if checked not in ("true", "false"):
            raise OperationError("automatic brightness switch does not report checked state")
        if (checked == "true") == enabled:
            return
        left, top, right, bottom = self._bounds(node)
        self.device.click(point=((left + right) // 2, (top + bottom) // 2))
        deadline = time.monotonic() + timeout
        while True:
            node = self._auto_switch(labels, resource_id)
            if node is not None and node.get("checked") == str(enabled).lower():
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OperationError("automatic brightness switch did not reach requested state")
            time.sleep(min(0.1, remaining))
