"""注册动态模型采集、解析和会话结束后的报告上传。"""
from __future__ import annotations

import logging
from dataclasses import replace

import pytest

from exfw.pytest_framework.core.runtime import EXFW_RUN_CONFIG_KEY, DeviceSpec, RunConfig
from exfw.pytest_framework.fixtures.artifacts import CASE_ARTIFACTS_KEY
from exfw.pytest_framework.plugin import prepare_session_output, read_run_config
from exfw.pytest_framework.result.store import get_session_result_store
from ..config import DynamicModelConfig, DynamicProject
from .runtime import DYNAMIC_MODEL_RUNTIME_KEY, start_dynamic_runtime


pytest_plugins = [
    "exfw.models.dynamic.dynamic_pytest.fixtures.recovery",
    "exfw.models.dynamic.dynamic_pytest.fixtures.time_sync",
    "exfw.models.dynamic.dynamic_pytest.fixtures.capture",
    "exfw.models.dynamic.dynamic_pytest.fixtures.device_info",
    "exfw.models.dynamic.dynamic_pytest.fixtures.case_context",
    "exfw.models.dynamic.dynamic_pytest.fixtures.config",
]


_DYNAMIC_FIXTURES = frozenset({
    "dynamic_main_device", "dynamic_main_device_info", "dynamic_pre_case_recovery", "dynamic_case_capture",
    "dynamic_case_time_context", "dynamic_case_context", "dynamic_model_config",
    "dynamic_capture_service", "dynamic_case_result_reporter",
})


def is_dynamic_item(item: pytest.Item) -> bool:
    """按动态基类或明确请求的动态能力识别最终选中的用例。"""
    fixtures = getattr(item, "fixturenames", ())
    return not _DYNAMIC_FIXTURES.isdisjoint(fixtures)


def _build_dynamic_run_config(session: pytest.Session) -> tuple[RunConfig, DynamicModelConfig, DeviceSpec]:
    """正式执行始终按整轮调度，调试默认只回放一轮。"""
    run, project = read_run_config(session, DynamicProject, require_testbed=True)
    assert run.testbed_name is not None
    main_spec = project.main_device_spec(run.testbed_name)
    if any(item.get_closest_marker("exfw_repeat") for item in session.items):
        raise ValueError("动态测试套不能使用 exfw_repeat。")

    debug = session.config.pluginmanager.hasplugin("exfw.debug.plugin")
    if run.rounds is not None and not debug:
        raise ValueError("正式动态测试套沿用 execution.rounds，不能使用 --exfw-rounds。")
    rounds = (run.rounds or 1) if debug else project.execution.rounds
    model = project.test_models.dynamic_model
    return replace(run, rounds=rounds, artifact_layout="round"), model.for_debug() if debug else model, main_spec


@pytest.hookimpl(wrapper=True)
def pytest_collection_finish(session: pytest.Session):
    """筛选后先校验配置，待公共会话初始化后装配动态服务。"""
    config = session.config
    active = not config.option.collectonly and (not session.testsfailed or config.option.continue_on_collection_errors)
    dynamic_items = [item for item in session.items if is_dynamic_item(item)] if active else []
    if not dynamic_items:
        return (yield)
    if len(dynamic_items) != len(session.items):
        raise pytest.UsageError(
            "动态用例与其他用例需要不同的目录、设备准备及轮次调度；"
            "请通过路径或 -k 筛选后分会话运行。"
        )
    try:
        run, model, main_spec = _build_dynamic_run_config(session)
        services = model.prepare()
        run = prepare_session_output(run, debug=config.pluginmanager.hasplugin("exfw.debug.plugin"), per_testbed=True)
        config.stash[EXFW_RUN_CONFIG_KEY] = run
    except (OSError, TypeError, ValueError) as error:
        raise pytest.UsageError(str(error)) from error

    result = yield
    start_dynamic_runtime(config, model, main_spec, services)
    return result


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus):
    """先排空后台队列。通用会话保存失败时由 pytest 传播异常，跳过上传收尾和处理汇总。"""
    runtime = session.config.stash.get(DYNAMIC_MODEL_RUNTIME_KEY, None)
    if runtime is None:
        return (yield)
    reporter = runtime.case_result_reporter
    reporter.shutdown(wait=True)
    result = yield
    report = reporter.upload_session(runtime.task_id)
    processing = reporter.summary()
    if report is not None:
        processing["report"] = report
        logging.getLogger("exfw.dynamic_model.plugin").info("报告上传结果 %s", report)
    get_session_result_store(session.config).update_extension("dynamic_model", {"processing": processing}, flush=True)
    return result


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    """动态模型用例失败时，标记对应设备需在下一用例开始前恢复桌面。"""

    outcome = yield
    report = outcome.get_result()

    if not is_dynamic_item(item):
        return

    # tryfirst 包装器在通用 case_results 钩子写完 teardown 结果后恢复。
    if report.when == "teardown":
        runtime = item.config.stash.get(DYNAMIC_MODEL_RUNTIME_KEY, None)
        artifacts = item.stash.get(CASE_ARTIFACTS_KEY, None)
        if runtime and artifacts is not None:
            runtime.case_result_reporter.case_finished(artifacts.round_no, artifacts.case_id)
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

    main_device = (getattr(item, "funcargs", None) or {}).get("dynamic_main_device")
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
    """回收后台资源，覆盖会话未能正常结束的情况。"""
    runtime = config.stash.get(DYNAMIC_MODEL_RUNTIME_KEY, None)
    if runtime is not None:
        try:
            runtime.case_result_reporter.close()
        except Exception:
            logging.getLogger(__name__).exception("关闭动态模型结果处理器失败")
