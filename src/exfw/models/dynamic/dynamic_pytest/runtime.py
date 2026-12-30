"""管理单个动态 pytest 会话的主设备、服务和轮次任务。"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import pytest

from exfw.aw.device import AdbCommands
from exfw.pytest_framework.core.runtime import EXFW_RUN_CONFIG_KEY, DeviceSpec
from exfw.pytest_framework.result.store import get_session_result_store
from exfw.pytest_framework.rounds.runner import get_or_create_round_task_runner
from ..capture.service import DynamicModelCaptureService
from ..config import DynamicModelConfig, ServiceConfig
from ..result import DynamicResultProcessor
from .round.round_capture import DynamicModelRoundCaptureTask


@dataclass
class DynamicModelRuntime:
    task_id: str
    config: DynamicModelConfig
    main_spec: DeviceSpec
    capture_service: DynamicModelCaptureService | None
    case_result_reporter: DynamicResultProcessor
    recovery_required_serials: set[str] = field(default_factory=set)


DYNAMIC_MODEL_RUNTIME_KEY: pytest.StashKey[DynamicModelRuntime] = pytest.StashKey()


def start_dynamic_runtime(
    config: pytest.Config, model: DynamicModelConfig, main_spec: DeviceSpec, services: ServiceConfig,
) -> None:
    """通用会话初始化完成后，按已校验的配置装配本次服务。"""
    run = config.stash[EXFW_RUN_CONFIG_KEY]
    store = get_session_result_store(config)
    capture = None
    if services.capture is not None:
        adb = AdbCommands(main_spec.serial)
        config.add_cleanup(adb.close)
        capture = DynamicModelCaptureService(adb=adb, profile=services.capture)
    reporter = DynamicResultProcessor(
        run.output_dir,
        store,
        analysis_profile=services.analysis,
        upload_url=services.upload_url,
        result_dir=model.upload.report_directory(run.output_dir.parent),
        finish_task=config.getoption("--task-id") is None,
        task_name=run.task_name,
    )
    config.stash[DYNAMIC_MODEL_RUNTIME_KEY] = DynamicModelRuntime(
        task_id=run.task_id,
        config=model,
        main_spec=main_spec,
        capture_service=capture,
        case_result_reporter=reporter,
    )

    store.update_extension("dynamic_model", {
        "task_id": run.task_id,
        "local_run_id": reporter.local_run_id,
        "capture_enabled": capture is not None,
        "analysis_enabled": services.analysis is not None,
        "upload_enabled": services.upload_url is not None,
    }, flush=True)
    logging.getLogger("exfw.dynamic_model.plugin").info(
        "动态模型性能处理：采集=%s，解析=%s，上传=%s",
        capture is not None, services.analysis is not None, services.upload_url is not None,
    )
    if capture is not None:
        get_or_create_round_task_runner(config).add_task(DynamicModelRoundCaptureTask(
            capture_service=capture,
            case_result_reporter=reporter,
            task_id=run.task_id,
        ))


def get_dynamic_model_runtime(config: pytest.Config) -> DynamicModelRuntime:
    runtime = config.stash.get(DYNAMIC_MODEL_RUNTIME_KEY, None)
    if runtime is None:
        raise RuntimeError("DynamicModelRuntime 未初始化。请确认动态模型 pytest 插件已加载。")
    return runtime
