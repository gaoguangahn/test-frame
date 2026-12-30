from __future__ import annotations

import logging
from collections.abc import Generator
from typing import Any

import pytest

from exfw.models.dynamic.capture.service import DynamicModelCaptureService
from exfw.models.dynamic.dynamic_pytest.runtime import get_dynamic_model_runtime
from exfw.models.dynamic.result import DynamicResultProcessor
from exfw.pytest_framework.core.artifacts import CaseArtifacts
from exfw.pytest_framework.core.time_context import CaseTimeContext

_logger = logging.getLogger("exfw.fixture.dynamic_model_capture")


@pytest.fixture(scope="session")
def dynamic_case_result_reporter(pytestconfig: pytest.Config) -> DynamicResultProcessor:
    """同一会话共用一个结果处理器。"""
    return get_dynamic_model_runtime(pytestconfig).case_result_reporter


@pytest.fixture(scope="session")
def dynamic_capture_service(pytestconfig: pytest.Config) -> DynamicModelCaptureService | None:
    """关闭性能采集时不创建采集服务。"""
    return get_dynamic_model_runtime(pytestconfig).capture_service


def _record_capture_failure(reporter, context, stage, error):
    try:
        reporter.record_capture_failure(context, stage, error)
    except Exception:
        _logger.exception("无法保存采集错误：serial=%s", context["serial"])


@pytest.fixture(scope="function")
def dynamic_case_capture(
    dynamic_main_device_info: dict[str, Any],
    dynamic_pre_case_recovery: None,
    case_artifacts: CaseArtifacts,
    dynamic_case_time_context: CaseTimeContext | None,
    dynamic_case_context: dict[str, Any],
    dynamic_capture_service: DynamicModelCaptureService | None,
    dynamic_case_result_reporter: DynamicResultProcessor,
) -> Generator[None, None, None]:
    """在用例前后采集，清单保存成功后才释放 Trace 记录并提交解析。"""
    serial = dynamic_main_device_info["serial"]
    service = dynamic_capture_service
    reporter = dynamic_case_result_reporter
    if service is not None:
        try:
            service.prepare_case(logs_dir=case_artifacts.case_dir / "logs")
        except Exception as error:
            _record_capture_failure(reporter, {**dynamic_case_context, "serial": serial}, "prepare", error)
            raise

    try:
        yield
    finally:
        # 等用例清理完再取快照，包含最后一次动作统计和 call 阶段的失败现场。
        context = {**dynamic_case_context, "serial": serial}
        if service is None:
            reporter.submit_case_result(context)
        else:
            _finish_case_capture(service, reporter, context, case_artifacts, dynamic_case_time_context)


def _finish_case_capture(
    service: DynamicModelCaptureService,
    reporter: DynamicResultProcessor,
    context: dict[str, Any],
    artifacts: CaseArtifacts,
    time_context: CaseTimeContext | None,
) -> None:
    serial = context["serial"]
    logs_dir = artifacts.case_dir / "logs"
    traces_dir = artifacts.case_dir / "traces"
    try:
        capture, snapshot = service.finish_case(
            logs_dir=logs_dir, traces_dir=traces_dir,
            root_dir=artifacts.root_dir, time_context=time_context,
        )
    except Exception as error:
        _logger.exception("用例采集失败：serial=%s, logs_dir=%s", serial, logs_dir)
        _record_capture_failure(reporter, context, "finish", error)
        return

    if not reporter.save_capture(context, capture):
        return

    try:
        service.acknowledge_traces(snapshot)
    except Exception:
        _logger.exception("释放已保存的 Trace 记录失败：serial=%s", serial)
    reporter.process_artifacts(context, capture)
