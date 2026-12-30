from __future__ import annotations

import logging
from typing import Any

from exfw.models.dynamic.capture.service import DynamicModelCaptureService
from exfw.models.dynamic.result import DynamicResultProcessor
from exfw.pytest_framework.core.artifacts import build_run_artifact_dir
from exfw.pytest_framework.rounds.tasks import RoundContext


class DynamicModelRoundCaptureTask:
    """动态模型 round 生命周期的日志采集与解析任务。"""

    def __init__(
        self,
        capture_service: DynamicModelCaptureService,
        case_result_reporter: DynamicResultProcessor,
        task_id: str,
    ) -> None:
        self._capture_service = capture_service
        self._case_result_reporter = case_result_reporter
        self._task_id = task_id

        self._logger = logging.getLogger("exfw.round_task.dynamic_model_capture")

    @property
    def name(self) -> str:
        return "dynamic_model_round_capture"

    def before_round(self, context: RoundContext) -> None:
        """在 round 开始前启动主设备的持续日志采集。"""

        self._capture_service.start_round_capture(logs_dir=self._build_round_logs_dir(context))

    def after_round(self, context: RoundContext) -> None:
        """停止 round 采集，并提交 round 日志解析、上传。"""

        capture = self._capture_service.stop_round_capture(root_dir=context.run_config.output_dir)
        try:
            self._case_result_reporter.submit_case_result(self._build_round_task_context(context), capture)
        except Exception:
            self._logger.exception(
                "动态模型 round 日志解析任务提交失败："
                "round=%03d, serial=%s, logs_dir=%s",
                context.round_no,
                self._capture_service.adb.serial,
                self._build_round_logs_dir(context),
            )

    @staticmethod
    def _build_round_logs_dir(context: RoundContext):
        """返回当前 round 的持续日志目录。"""

        round_dir = build_run_artifact_dir(
            output_dir=context.run_config.output_dir,
            round_no=context.round_no,
        )

        return round_dir / "logs"

    def _build_round_task_context(self, context: RoundContext) -> dict[str, Any]:
        """构建 round 日志解析、上传所需的上下文。"""

        return {
            "task_id": self._task_id,
            "serial": self._capture_service.adb.serial,
            "round": context.round_no,
            "case": "__round_logs__",
            "step": "__round__",
        }
