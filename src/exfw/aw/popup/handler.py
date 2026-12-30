from __future__ import annotations

import logging
import time
from functools import cached_property
from typing import Any

from .detector import PopupDetector


class PopupHandler:
    """借用调用方注入的设备。只通过其 click 和 back 执行动作，保留设备包装器的行为。"""

    __case_api__ = "popup_handler"

    def __init__(self, device) -> None:
        self.device = device
        self.logger = logging.getLogger(__name__)

    @cached_property
    def popup_detector(self) -> PopupDetector:
        """首次需要检测时创建的识别器，单次处理使用 handle。"""
        return PopupDetector()

    def handle(
        self, watcher: list[dict[str, Any]] | None = None, cv: bool = False
    ) -> bool:
        """单次处理弹窗或遮挡。

        在当前画面尝试一次，执行处理动作返回 True，否则 False。偶发遮挡可以缺席，
        无需断言返回值。watcher 规则包含现场识别条件与 action，可点击识别按钮、
        点击另一个 target 或按 back。
        cv=True 在 watcher 未命中时将截图发往配置的识别服务，默认关闭。当前 watcher 检测器只产出 click/back，
        规则 action.type="cv" 不能单独触发图像处理。
        """

        if watcher:
            action, coord = self.popup_detector.detect_watcher(
                device=self.device.device, watcher=watcher
            )

            if action in ("click", "back"):
                self._execute_action(action=action, coord=coord, source="watcher")
                return True

        if cv:
            return self._handle_cv_popup()

        return False

    def handle_continuously(
        self,
        watcher: list[dict[str, Any]] | None = None,
        cv: bool = False,
        *,
        timeout: float = 5.0,
        interval: float = 0.5,
    ) -> int:
        """持续处理弹窗或遮挡。

        在整个窗口内按 interval 重复尝试，不因一次未命中提前结束，返回成功执行处理的
        次数。timeout 和 interval 均为正秒数。适合有现场依据的延迟或连续遮挡。
        watcher 规则同 handle；仅 cv=True 时在 watcher 未命中后截图兜底。
        当前 watcher 检测器只产出 click/back，action.type="cv" 不能单独触发图像处理。
        """

        if timeout <= 0:
            raise ValueError(f"timeout 必须大于 0，当前值：{timeout}")

        if interval <= 0:
            raise ValueError(f"interval 必须大于 0，当前值：{interval}")

        handled_count = 0
        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:
            if self.handle(watcher=watcher, cv=cv):
                handled_count += 1

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break

            time.sleep(min(interval, remaining))

        if handled_count:
            self.logger.info("连续弹窗处理完成：handled=%s", handled_count)

        return handled_count

    def _handle_cv_popup(self) -> bool:
        """执行一次 CV 弹窗检测与关闭。"""

        image = self.device.screenshot()

        click_coord, _, _ = self.popup_detector.detect_image(image=image)

        if click_coord is None:
            self.logger.debug("CV 未检测到可处理的弹窗关闭按钮")
            return False

        x, y = click_coord

        self._execute_action(action="click", coord=(int(x), int(y)), source="cv")

        return True

    def _execute_action(
        self, *, action: str, coord: tuple[int, int], source: str
    ) -> None:
        """执行弹窗处理动作。"""

        if action == "back":
            self.logger.info("检测到弹窗，执行返回关闭：source=%s", source)
            self.device.back()
            return

        if action == "click":
            x, y = coord

            self.logger.info(
                "检测到弹窗，执行坐标点击：source=%s, x=%s, y=%s", source, x, y
            )
            self.device.click(point=(x, y))
            return

        self.logger.warning(
            "弹窗检测返回了不支持的动作：source=%s, action=%s", source, action
        )
