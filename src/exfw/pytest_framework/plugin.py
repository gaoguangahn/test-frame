"""注册通用测试入口，初始化运行配置、日志和轮次调度。"""
from __future__ import annotations

import logging
import os
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from .core.artifacts import build_session_output_dir
from .core.config_loader import TestbedConfig
from exfw.project_config import find_project_config, load_project_config, resolve_project_path
from .core.logging_setup import configure_logging
from .core.runtime import EXFW_RUN_CONFIG_KEY, RunConfig
from .result.store import get_session_result_store
from .rounds.runner import get_or_create_round_task_runner
from .rounds.scheduler import RoundSchedulerPlugin

pytest_plugins = [
    "exfw.pytest_framework.fixtures.run_config",
    "exfw.pytest_framework.fixtures.devices",
    "exfw.pytest_framework.fixtures.rounds",
    "exfw.pytest_framework.fixtures.logging",
    "exfw.pytest_framework.fixtures.artifacts",
    "exfw.pytest_framework.fixtures.ai",
    "exfw.pytest_framework.fixtures.steps",
    "exfw.pytest_framework.hooks.session_results",
    "exfw.pytest_framework.hooks.case_results",
    "exfw.pytest_framework.hooks.log_context",
]


def pytest_addoption(parser: pytest.Parser) -> None:
    """
    注册框架运行所需的命令行参数。

    此 Hook 在 pytest 参数解析阶段调用。
    """
    group = parser.getgroup("exfw", "EXFW 测试框架选项")

    group.addoption(
        "--project-config",
        action="store",
        default=None,
        metavar="PATH",
        help="项目 YAML 路径；默认从 pytest 项目根目录向上查找 project.yaml。",
    )

    group.addoption(
        "--testbed",
        action="store",
        default=None,
        metavar="NAME",
        help="测试床名称，例如：lab_a",
    )

    group.addoption("--task-id", metavar="ID", help="批次唯一标识，省略时自动生成。")
    group.addoption("--exfw-rounds", type=int, metavar="N", help="通用会话或调试回放按整套执行 N 轮。")


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "exfw_repeat(n): 按用例连续执行 n 次，每次独立归档")
    # 终端和文件各自控制详细程度。尊重显式 --tb 和 pytest 配置。
    args = (*config.getini("addopts"), *os.getenv("PYTEST_ADDOPTS", "").split(),
            *config.invocation_params.args)
    if config.option.tbstyle == "auto" and not any(str(arg).split("=")[0] == "--tb" for arg in args):
        config.option.tbstyle = "short"
    if config.pluginmanager.hasplugin("logging"):
        if not os.environ.get("EXFW_RUNNER_MODE") and not (
            config.getoption("log_cli_level") or config.getini("log_cli_level")
        ):
            config.option.log_cli_level = "INFO"
        if config.getoption("log_level") is None and not config.getini("log_level"):
            config.option.log_level = "WARNING"


def read_run_config[T: TestbedConfig](
    session: pytest.Session, schema: type[T], *, require_testbed: bool = False,
) -> tuple[RunConfig, T]:
    """读取会话输入。此时 output_dir 为输出根目录，校验和选床不创建文件。"""
    config = session.config
    config_value = config.getoption("--project-config")
    task_id = config.getoption("--task-id")
    if task_id is not None and (not task_id.strip() or task_id != task_id.strip()
                                or any(c in task_id for c in "/?#\\") or task_id in (".", "..")):
        raise ValueError("--task-id 必须是有效的非空标识。")
    if config_value is not None and not config_value.strip():
        raise ValueError("--project-config 必须是非空路径。")
    path = Path(config_value).expanduser().resolve() if config_value else find_project_config(config.rootpath)
    project = load_project_config(path, schema)
    needs_devices = require_testbed or any("devices" in getattr(item, "fixturenames", ()) for item in session.items)
    bed = project.select_bed(config.getoption("--testbed"), required=needs_devices)
    specs = project.testbeds[bed].specs if bed else ()
    execution = project.execution
    rounds = config.getoption("--exfw-rounds")
    if rounds is not None and rounds < 1:
        raise ValueError("--exfw-rounds 必须是正整数。")

    return RunConfig(
        config_path=path, testbed_name=bed, device_specs=specs,
        output_dir=resolve_project_path(path.parent, execution.output_dir), task_name=execution.name,
        rounds=rounds, task_id=task_id or uuid4().hex,
    ), project


def prepare_session_output(
    run: RunConfig, *, debug: bool, per_testbed: bool,
) -> RunConfig:
    """按已确定的归档范围创建目录。调试始终使用独立目录。"""
    output = run.output_dir
    if debug:
        output = output / "debug_runs" / uuid4().hex
    else:
        output = output / (run.task_name or uuid4().hex)
    output = build_session_output_dir(output, run.testbed_name if per_testbed else None)
    try:
        output.mkdir(parents=True, exist_ok=False)
    except FileExistsError as error:
        raise ValueError(f"结果目录已存在，请修改 execution.name：{output}") from error
    return replace(run, output_dir=output)


def _build_run_config(session: pytest.Session) -> RunConfig:
    config = session.config
    run, _ = read_run_config(session, TestbedConfig)
    return prepare_session_output(
        run,
        debug=config.pluginmanager.hasplugin("exfw.debug.plugin"),
        per_testbed=config.getoption("--task-id") is not None,
    )


@pytest.hookimpl(tryfirst=True)
def pytest_collection_finish(session: pytest.Session) -> None:
    """筛选结束后再确定设备、目录和调度，避免空收集消耗任务名。"""
    config = session.config
    if config.option.collectonly or not session.items:
        return
    if session.testsfailed and not config.option.continue_on_collection_errors:
        return
    try:
        run = config.stash.get(EXFW_RUN_CONFIG_KEY, None)
        if run is None:
            run = _build_run_config(session)
            config.stash[EXFW_RUN_CONFIG_KEY] = run
        if run.rounds is not None:
            get_or_create_round_task_runner(config)
            config.pluginmanager.register(RoundSchedulerPlugin(), name="exfw-round-scheduler")

        log_file, close_logging = configure_logging(run.output_dir)
        config.add_cleanup(close_logging)
        get_session_result_store(config).initialize()
        logging.getLogger("exfw.plugin").info(
            "测试开始 task=%s testbed=%s devices=%s rounds=%s log=%s",
            run.task_id, run.testbed_name, [spec.serial for spec in run.device_specs], run.rounds, log_file,
        )
    except (OSError, TypeError, ValueError) as error:
        raise pytest.UsageError(str(error)) from error

    reporter = config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None and not os.environ.get("EXFW_RUNNER_MODE"):
        reporter.write_line(f"调试输出目录 {run.output_dir}")
