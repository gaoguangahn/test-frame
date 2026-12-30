"""按设备等待页面。只汇报条件是否成立，是否断言由用例决定。"""
from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from typing import Any

import cv2

from exfw.aw.cv.template_match import TemplateMatchCapability
from exfw.aw.device.android.capabilities.ui import _page_element_conditions
from exfw.aw.popup import PopupHandler

VerifyFailedHandler = Callable[[], bool | None]
Verifier = Callable[[], bool]


class PageWaiter:
    """使用已连接的设备或其动作包装器，不创建连接，不持有会话。"""

    __case_api__ = "page_waiter"

    _template_interpolation = cv2.INTER_AREA
    _template_downscale = 1.0

    def __init__(
        self,
        device,
        popup_handler: PopupHandler | None = None,
        *,
        logger: logging.Logger | None = None,
    ) -> None:
        self.device = device
        self.popup_handler = PopupHandler(device) if popup_handler is None else popup_handler
        self.logger = logger or logging.getLogger("exfw.PageWaiter")

    def wait_activity(
        self,
        activity: str,
        *,
        timeout: float = 5.0,
        interval: float = 1.0,
        watcher: list[dict[str, Any]] | None = None,
        cv: bool = False,
        on_failed: VerifyFailedHandler | None = None,
        package: str | None = None,
    ) -> bool:
        """等待 Activity 切换至目标页面。

        activity 是完整类名，提供 package 时包名也必须精确匹配。仅检查前台，
        不能证明控件已就绪或遮挡已消失。
        timeout、interval 单位为秒。成功返回 True，超时返回 False。
        每次未命中执行可选 on_failed，每两次未命中按 watcher 尝试处理弹窗。
        仅 cv=True 时允许向识别服务发送截图兜底。
        """
        if not activity:
            raise ValueError("activity 不能为空")
        if package is not None and not package:
            raise ValueError("package 不能为空")

        def matches() -> bool:
            current_package, current_activity = self.device.top_activity()
            self.logger.debug("前台检查：目标=%s，当前=%s/%s", activity, current_package, current_activity)
            return current_activity == activity and (package is None or current_package == package)

        return self._wait(
            matches, f"Activity验证 activity={activity} package={package}",
            timeout=timeout, interval=interval, watcher=watcher, cv=cv, on_failed=on_failed,
        )

    def wait_ui(
        self,
        judge_elements: dict,
        *,
        timeout: float = 5.0,
        interval: float = 1.0,
        watcher: list[dict[str, Any]] | None = None,
        cv: bool = False,
        on_failed: VerifyFailedHandler | None = None,
    ) -> bool:
        """等待控件出现。

        judge_elements 同 AdbDriver.check_page_elements，支持 text、textContains、
        description、descriptionContains、resourceId、resourceIdMatches。同一时点的多个 UI
        条件优先一次传入。各字段及列表各项都要出现，可由不同节点满足。
        例如 {"text": ["搜索结果", "筛选"]} 要求两段文字同时存在。
        要求同一节点满足多个属性时用 find_elements 或 get_ui_tree().find。
        timeout、interval 单位为秒。成功返回 True，超时返回 False。
        每次未命中执行可选 on_failed，每两次未命中按 watcher 尝试处理遮挡。
        仅 cv=True 时允许向识别服务发送截图兜底。目标已可见时不主动处理遮挡。
        """
        if not judge_elements:
            raise ValueError("judge_elements 不能为空")
        _page_element_conditions(judge_elements)

        return self._wait(
            lambda: self.device.check_page_elements(**judge_elements), f"UI元素验证 judge={judge_elements}",
            timeout=timeout, interval=interval, watcher=watcher, cv=cv, on_failed=on_failed,
        )

    def wait_template(
        self,
        template_path: str,
        *,
        timeout: float = 5.0,
        interval: float = 1.0,
        score_threshold: float = 0.7,
        watcher: list[dict[str, Any]] | None = None,
        cv: bool = False,
        on_failed: VerifyFailedHandler | None = None,
    ) -> bool:
        """等待图片模板出现。

        template_path 是本地可读模板路径，图片宽高均至少 4 像素。
        score_threshold 为匹配最低分数，默认 0.7。匹配本身在本地执行。
        timeout、interval 单位为秒。成功返回 True，超时返回 False。
        每次未命中执行可选 on_failed，每两次未命中按 watcher 尝试处理遮挡。
        仅 cv=True 时允许向识别服务发送截图兜底。
        """
        if not os.path.isfile(template_path):
            raise ValueError(f"模板不存在或不是文件：{template_path}")

        return self._wait(
            lambda: self._match_template(template_path, score_threshold=score_threshold),
            f"模板验证 template={template_path}",
            timeout=timeout, interval=interval, watcher=watcher, cv=cv, on_failed=on_failed,
        )

    def _wait(
        self,
        verifier: Verifier,
        verify_name: str,
        *,
        timeout: float,
        interval: float,
        watcher: list[dict[str, Any]] | None,
        cv: bool,
        on_failed: VerifyFailedHandler | None,
    ) -> bool:
        if timeout <= 0:
            raise ValueError(f"timeout 必须大于 0，当前值：{timeout}")
        if interval <= 0:
            raise ValueError(f"interval 必须大于 0，当前值：{interval}")

        start = time.monotonic()
        attempt = 0
        while time.monotonic() - start < timeout:
            attempt += 1
            if verifier():
                self.logger.debug("页面验证通过：name=%s", verify_name)
                return True

            if on_failed is not None:
                try:
                    on_failed()
                except Exception as error:
                    error.add_note(f"页面验证回调异常：{verify_name}")
                    raise
            # 沿用原处理间隔和复检时机，动作本身不等价于到达目标页面。
            if attempt % 2 == 0:
                try:
                    self.popup_handler.handle(watcher=watcher, cv=cv)
                except Exception as error:
                    error.add_note(f"弹窗处理异常：{verify_name}")
                    raise
            time.sleep(interval)

        self.logger.warning("页面验证超时：%s，耗时=%.2fs，尝试=%s次",
                            verify_name, time.monotonic() - start, attempt)
        return False

    def _match_template(self, template_path: str, *, score_threshold: float) -> bool:
        template = cv2.imread(template_path, cv2.IMREAD_GRAYSCALE)
        if template is None:
            raise ValueError(f"【模板验证】模板加载失败：{template_path}")

        height, width = template.shape[:2]
        if width < 4 or height < 4:
            raise ValueError(f"【模板验证】模板尺寸过小：{template_path}, width={width}, height={height}")

        resized_template = cv2.resize(
            template, (width // 2, height // 2), interpolation=self._template_interpolation
        )
        screenshot = self.device.screenshot(scale_factor=0.5)
        if screenshot is None:
            self.logger.warning("页面验证截图失败")
            return False
        try:
            return TemplateMatchCapability.exists(
                image=screenshot, template=resized_template, threshold=score_threshold,
                downscale=self._template_downscale,
            )
        except Exception as error:
            error.add_note(f"页面验证模板匹配异常：template={template_path}")
            raise
