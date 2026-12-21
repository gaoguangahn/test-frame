"""注册通用测试入口，初始化运行配置、日志和轮次调度。"""
from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

from .core.artifacts import build_session_output_dir
from .core.config_loader import (
    load_project_config,
    load_testbed_devices,
    resolve_project_path,
)
from uuid import uuid4
from exfw.project_config import execution_rounds, find_project_config, resolve_task_dir
from .core.logging_setup import configure_logging
from .core.runtime import EXFW_RUN_CONFIG_KEY, RunConfig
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


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """解析 EXFW 配置并构造本次运行的 RunConfig。"""
    try:
        config_value = config.getoption("--project-config")
        testbed_value = config.getoption("--testbed")
        task_id = config.getoption("--task-id")
        if task_id is not None and (not task_id.strip() or task_id != task_id.strip()
                                    or any(c in task_id for c in "/?#\\") or task_id in (".", "..")):
            raise ValueError("--task-id 必须是有效的非空标识。")

        if config_value is not None and (not isinstance(config_value, str) or not config_value.strip()):
            raise ValueError("--project-config 必须是非空路径。")

        if testbed_value is not None and not isinstance(testbed_value, str):
            raise ValueError("--testbed 必须是有效的测试床名称。")

        # 配置文件本身可使用当前工作目录下的相对路径；
        # 一旦解析完成，项目根目录固定为其父目录。
        config_path = (Path(config_value).expanduser().resolve() if config_value
                       else find_project_config(config.rootpath))

        project_config = load_project_config(config_path)
        project_root = config_path.parent

        testbed_name = testbed_value
        if testbed_name is None and config.pluginmanager.hasplugin("exfw.models.dynamic.dynamic_pytest.plugin"):
            testbeds = project_config.get("testbeds") or {}
            if len(testbeds) == 1:
                testbed_name = next(iter(testbeds))
            elif len(testbeds) > 1:
                raise ValueError("配置包含多个 testbed，请通过 --testbed NAME 选择调试设备。")
        rounds = execution_rounds(project_config)
        named = "execution" in project_config
        output_root = (resolve_task_dir(project_root, project_config) if named
                       else resolve_project_path(project_root, "outputs"))
        if config.pluginmanager.hasplugin("exfw.debug.plugin"):
            # 调试重跑不占用正式任务名，也不覆盖上次失败现场。
            output_root = (output_root.parent if named else output_root) / "debug_runs" / uuid4().hex
            if rounds is not None:
                rounds = 1
        output_dir = build_session_output_dir(output_root, testbed_name)
        device_specs = load_testbed_devices(project_config, testbed_name) if testbed_name is not None else ()
        # 收集用例不创建会话，否则正式执行会与本次空目录冲突。
        if config.option.collectonly:
            return
        # 多设备可共享任务目录，但同一测试床不能覆盖之前的会话。
        try:
            output_dir.mkdir(parents=True, exist_ok=not named)
        except FileExistsError as error:
            raise ValueError(f"结果目录已存在，请修改 execution.name：{output_dir}") from error

        run_config = RunConfig(
            config_path=config_path,
            testbed_name=testbed_name,
            device_specs=device_specs,
            output_dir=output_dir,
            project_config=project_config,
            rounds=rounds, task_id=task_id or uuid4().hex,
        )

        config.stash[EXFW_RUN_CONFIG_KEY] = run_config

        log_file, close_logging = configure_logging(run_config.output_dir)
        config.add_cleanup(close_logging)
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

        logger = logging.getLogger("exfw.plugin")

        get_or_create_round_task_runner(config)

        config.pluginmanager.register(
            RoundSchedulerPlugin(),
            name="exfw-round-scheduler",
        )

        logger.info(
            "测试开始 task=%s testbed=%s devices=%s rounds=%s log=%s",
            run_config.task_id, run_config.testbed_name,
            [device.serial for device in run_config.device_specs], run_config.rounds,
            log_file,
        )

    except (OSError, TypeError, ValueError) as error:
        raise pytest.UsageError(str(error)) from error


@pytest.hookimpl(trylast=True)
def pytest_sessionstart(session: pytest.Session) -> None:
    if os.environ.get("EXFW_RUNNER_MODE"):
        return
    config = session.config
    run_config = config.stash.get(EXFW_RUN_CONFIG_KEY, None)
    reporter = config.pluginmanager.get_plugin("terminalreporter")
    if run_config is not None and reporter is not None:
        reporter.write_line(f"调试输出目录 {run_config.output_dir}")
