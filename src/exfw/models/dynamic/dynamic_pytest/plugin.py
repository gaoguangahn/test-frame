"""注册动态模型采集、解析和会话结束后的报告上传。"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import replace
import pytest

from exfw.aw.device.errors import DeviceUnavailableError
from exfw.models.dynamic.result import DynamicResultProcessor
from exfw.models.dynamic.upload.paths import report_directory
from exfw.pytest_framework.core.artifacts import build_case_id
from exfw.pytest_framework.core.runtime import EXFW_RUN_CONFIG_KEY, EXFW_CURRENT_ROUND_KEY
from exfw.pytest_framework.result.store import get_session_result_store
from exfw.pytest_framework.rounds.runner import get_or_create_round_task_runner

from exfw.models.dynamic.capture.service import DynamicModelCaptureService
from .round.round_capture import DynamicModelRoundCaptureTask
from .config import DynamicProcessingConfig, load_dynamic_model_config
from .runtime import DYNAMIC_MODEL_RUNTIME_KEY, DynamicModelRuntime


pytest_plugins = [
    "exfw.models.dynamic.dynamic_pytest.fixtures.recovery",
    "exfw.models.dynamic.dynamic_pytest.fixtures.time_sync",
    "exfw.models.dynamic.dynamic_pytest.fixtures.capture",
    "exfw.models.dynamic.dynamic_pytest.fixtures.device_info",
    "exfw.models.dynamic.dynamic_pytest.fixtures.keyboard",
    "exfw.models.dynamic.dynamic_pytest.fixtures.upload_context",
    "exfw.models.dynamic.dynamic_pytest.fixtures.config",
]


def pytest_configure(config: pytest.Config) -> None:
    """初始化动态模型专用 pytest 扩展。"""

    logger = logging.getLogger("exfw.dynamic_model.plugin")

    if config.option.collectonly:
        return
    if EXFW_RUN_CONFIG_KEY not in config.stash:
        raise pytest.UsageError(
            "dynamic_model pytest 插件依赖 pytest_ext.plugin。"
            "请确保项目根 conftest.py 已加载 pytest_ext.plugin。"
        )

    debug = config.pluginmanager.hasplugin("exfw.debug.plugin")
    runtime = config.stash.get(DYNAMIC_MODEL_RUNTIME_KEY, None)

    if runtime is None:
        run_config = config.stash[EXFW_RUN_CONFIG_KEY]
        try:
            dynamic_model_config = load_dynamic_model_config(run_config.project_config)
            if debug:
                # 仅覆盖本次动态模型回放，不修改项目配置或其他模型的运行参数。
                dynamic_model_config = replace(
                    dynamic_model_config,
                    processing=DynamicProcessingConfig(analysis_enabled=False, upload_enabled=False),
                )
            processing = dynamic_model_config.processing
        except (TypeError, ValueError) as error:
            raise pytest.UsageError(f"动态模型配置无效：{error}") from error

        try:
            capture_service = DynamicModelCaptureService()
        except (OSError, TypeError, ValueError) as error:
            raise pytest.UsageError(f"动态模型采集配置无效：{error}") from error

        task_id = run_config.task_id

        try:
            task_dir = run_config.output_dir.parent if run_config.testbed_name else run_config.output_dir
            reporter = DynamicResultProcessor(
                run_config.output_dir,
                get_session_result_store(config),
                analysis_enabled=processing.analysis_enabled,
                upload_enabled=processing.upload_enabled,
                result_dir=(
                    report_directory(task_dir, run_config.project_config, run_config.project_root)
                    if processing.upload_enabled else None
                ),
                finish_task=config.getoption("--task-id") is None,
                task_name=run_config.project_config.get("execution", {}).get("name"),
            )
        except (OSError, TypeError, ValueError) as error:
            raise pytest.UsageError(f"动态模型解析配置无效：{error}") from error

        runtime = DynamicModelRuntime(
            task_id=task_id,
            config=dynamic_model_config,
            capture_service=capture_service,
            case_result_reporter=reporter,
        )

        config.stash[DYNAMIC_MODEL_RUNTIME_KEY] = runtime

        get_session_result_store(config).update_extension(
            "dynamic_model",
            {
                "task_id": task_id,
                "local_run_id": reporter.local_run_id,
                "analysis_enabled": processing.analysis_enabled,
                "upload_enabled": processing.upload_enabled,
            },
        )
        logger.info("动态模型结果处理：解析=%s，上传=%s", processing.analysis_enabled, processing.upload_enabled)

    # 即使只执行一轮，注册轮次任务也会启动持续采集。用例级 fixture 仍正常执行。
    if debug:
        logger.info("动态模型调试：跳过轮次级采集，保留用例级日志和 Trace")
        return

    round_task_runner = get_or_create_round_task_runner(config)

    round_task_runner.add_task(
        DynamicModelRoundCaptureTask(
            capture_service=runtime.capture_service,
            case_result_reporter=runtime.case_result_reporter,
            task_id=runtime.task_id,
        )
    )

    logger.debug("动态模型 pytest 扩展初始化完成。")


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus):
    """排空解析与上传队列，等待会话汇总写入后结束设备。"""
    runtime = session.config.stash.get(DYNAMIC_MODEL_RUNTIME_KEY, None)
    reporter = runtime.case_result_reporter if runtime else None
    if reporter is not None:
        reporter.shutdown(wait=True)
    yield
    if reporter is None:
        return
    processing = {}
    if runtime.config.processing.upload_enabled:
        processing["report"] = reporter.upload_session(runtime.task_id)
        logging.getLogger("exfw.dynamic_model.plugin").info("报告上传结果 %s", processing["report"])
    processing.update(reporter.summary())
    get_session_result_store(session.config).update_extension("dynamic_model", {"processing": processing})


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    """动态模型用例失败时，标记对应设备需在下一用例开始前恢复桌面。"""

    outcome = yield
    report = outcome.get_result()

    # tryfirst 包装器在通用 case_results 钩子写完 teardown 结果后恢复。
    if report.when == "teardown":
        runtime = item.config.stash.get(DYNAMIC_MODEL_RUNTIME_KEY, None)
        if runtime and runtime.config.processing.upload_enabled and runtime.case_result_reporter:
            number = item.config.stash.get(EXFW_CURRENT_ROUND_KEY, 1)
            runtime.case_result_reporter.case_finished(number, build_case_id(report.nodeid))
        return
    if report.when != "call" or not report.failed:
        return

    capture = getattr(item, "_dynamic_capture_failure", None)
    if capture is not None:
        try:
            capture(getattr(report, "exfw_debug_scene", None))
        except Exception as error:
            logging.getLogger(__name__).warning("采集失败现场异常：%s", error)

    runtime = item.config.stash.get(DYNAMIC_MODEL_RUNTIME_KEY, None)
    if runtime is None:
        return

    devices = item.funcargs.get("devices") if hasattr(item, "funcargs") else None
    if not isinstance(devices, Mapping):
        return

    try:
        main_device = devices.get("main")
    except DeviceUnavailableError:
        return
    serial = getattr(main_device, "serial", None)
    if not isinstance(serial, str) or not serial:
        return

    runtime.recovery_required_serials.add(serial)
    logging.getLogger("exfw.dynamic_model.plugin").debug(
        "动态模型用例失败，已标记下个用例开始前恢复桌面：nodeid=%s, serial=%s",
        item.nodeid,
        serial,
    )


def pytest_unconfigure(config: pytest.Config) -> None:
    """关闭动态模型后台解析、上报及上传资源。"""

    logger = logging.getLogger("exfw.dynamic_model.plugin")

    runtime = config.stash.get(
        DYNAMIC_MODEL_RUNTIME_KEY,
        None,
    )

    if runtime is None or runtime.case_result_reporter is None:
        return

    try:
        # CaseResultReporter 内部依次等待并关闭：
        # 1. case / round 编排线程池；
        # 2. Log / Trace 解析线程池；
        # 3. 异步上传器。
        runtime.case_result_reporter.shutdown(wait=True)

    except Exception:
        logger.exception("关闭动态模型用例结果上报器失败。")
