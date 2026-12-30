"""动态设备与动作统计注入，在清理前采集失败现场，诊断失败不影响主异常。"""
from __future__ import annotations

import re
from collections.abc import Generator
from functools import cached_property
from typing import Any

import cv2
import pytest

from exfw.aw.device import AdbDriver
from exfw.aw.popup import PopupHandler
from exfw.aw.verify import PageWaiter
from exfw.pytest_framework import DeviceCase, Step

from .device import DynamicDevice
from .device.action_stats import ActionStatsRecorder
from .config import DynamicModelConfig
from .capture.trace import DynamicTraceCollector


class DynamicCase(DeviceCase[DynamicDevice]):
    """动态模型测试基类。"""

    # 本次执行的用例上下文
    dynamic_case_context: dict[str, Any]
    dynamic_model_config: DynamicModelConfig
    action_stats: ActionStatsRecorder

    tracer: DynamicTraceCollector

    @property
    def device(self) -> DynamicDevice:
        """本条用例的 main，业务操作、等待和弹窗共用同一个统计器。"""
        return self._dynamic_device

    @cached_property
    def page_waiter(self) -> PageWaiter:
        """等待主机页面就绪，弹窗动作经过当前用例的动态设备。"""
        return PageWaiter(self.device)

    @property
    def popup_handler(self) -> PopupHandler:
        """主动处理主机弹窗时复用等待器的处理器。"""
        return self.page_waiter.popup_handler

    @pytest.fixture(autouse=True)
    def _inject_dynamic_model_context(
        self,
        request: pytest.FixtureRequest,
        _inject_common_context,
        _inject_device_context,
        dynamic_main_device: AdbDriver,
        dynamic_case_context: dict[str, Any],
        dynamic_model_config: DynamicModelConfig,
        dynamic_capture_service,
        dynamic_case_capture: None,
    ) -> Generator[None, None, None]:
        """注入动态模型测试专属上下文与能力。"""
        round_no = self.current_round
        if round_no is None:
            pytest.fail("动态模型未初始化当前轮次。", pytrace=False)

        def sync_action_stats(stats: dict[str, int]) -> None:
            dynamic_case_context["action_stats"] = stats

        self.action_stats = ActionStatsRecorder(on_change=sync_action_stats)
        dynamic_case_context["action_stats"] = self.action_stats.snapshot()

        self._dynamic_device = DynamicDevice(dynamic_main_device, self.action_stats)
        self.dynamic_case_context = dynamic_case_context
        self.dynamic_model_config = dynamic_model_config
        if dynamic_capture_service is None:
            self.tracer = DynamicTraceCollector(collector=None, case_name=request.node.name, round_no=round_no)
        else:
            self.tracer = dynamic_capture_service.create_tracer(
                case_name=request.node.name, round_no=round_no,
            )
        self._step_index = 0

        # call 报告钩子在清理前抓取现场，采集 fixture 在清理后连同最终动作统计保存。
        def record_failure(captured=None):
            scene = self._failure_scene() if captured is None else captured
            if scene:
                dynamic_case_context["failure_scene"] = scene

        request.node._dynamic_capture_failure = record_failure
        try:
            yield
        finally:
            del request.node._dynamic_capture_failure
            self.__dict__.pop("page_waiter", None)
            del self._dynamic_device

    def _failure_scene(self) -> dict[str, str]:
        scene = {}
        try:
            screenshot = self.capture_failure_screenshot()
            if screenshot:
                scene["screenshot"] = str((self.case_artifacts.case_dir / screenshot)
                                          .relative_to(self.case_artifacts.root_dir))
        except Exception as error:
            self.test_logger.warning("失败截图不可用：%s", error)
        try:
            package, activity = self.device.top_activity()
            if package:
                scene["package"] = package
            if activity:
                scene["activity"] = activity
        except Exception as error:
            self.test_logger.warning("无法读取失败时的前台页面：%s", error)
        if scene:
            self.test_logger.info("失败现场 %s", scene)
        return scene

    def step(
        self, description: str, *, screenshot: bool | None = None, **extra: Any
    ) -> dict[str, Any]:
        """记录业务步骤。

        description 写业务目的。screenshot 省略时遵循模型 steps.screenshot 配置。
        返回步骤字典，**extra 会附加到记录中，例如
        self.step("打开详情", screenshot=True, item_index=2)。
        """

        self._step_index += 1

        if screenshot is None:
            screenshot = self.dynamic_model_config.steps.screenshot

        if screenshot:
            screenshot_path = self.capture_screenshot(
                description=description, step_index=self._step_index
            )

            if screenshot_path is not None:
                extra["screenshot_path"] = screenshot_path

        return Step(description, **extra)

    def capture_failure_screenshot(self) -> str | None:
        """保存失败现场。

        截取当前主机界面并保存到步骤图片目录，返回相对用例产物目录的路径，失败时
        返回 None。通常由框架失败钩子调用。
        """

        return self.capture_screenshot(
            description="用例失败",
            step_index=self._step_index + 1,
        )

    def capture_screenshot(self, *, description: str, step_index: int) -> str | None:
        """主动保存步骤截图。

        传业务说明 description 和步骤序号 step_index，保存主设备当前页面，返回相对
        当前用例产物目录的路径。截图失败返回 None，不影响测试执行。
        """

        try:
            picture_dir = self.case_artifacts.case_dir / "pictures"
            picture_dir.mkdir(parents=True, exist_ok=True)
            self.case_artifacts.directories["pictures_dir"] = picture_dir

            safe_description = self._safe_filename(description)
            absolute_path = picture_dir / f"step_{step_index:03d}_{safe_description}.jpg"
            image = self.device.screenshot()

            if image is None:
                raise RuntimeError("设备截图结果为空")

            success, encoded_image = cv2.imencode(
                absolute_path.suffix,
                image,
                [cv2.IMWRITE_JPEG_QUALITY, 85],
            )

            if not success:
                raise RuntimeError("截图 JPEG 编码失败")

            encoded_image.tofile(str(absolute_path))
        except Exception:
            self.test_logger.exception(
                "步骤截图失败：step=%s, description=%s", step_index, description
            )
            return None

        return str(absolute_path.relative_to(self.case_artifacts.case_dir))

    @staticmethod
    def _safe_filename(value: str, max_length: int = 80) -> str:
        """将步骤描述转换成安全文件名。"""

        filename = re.sub(r'[\\/:*?"<>|\s]+', "_", value).strip("_")
        return filename[:max_length] or "step"
