from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import re
from typing import Any

from exfw.project_config import load_project_config, resolve_project_path
from exfw.pytest_framework.core.artifacts import build_session_output_dir
from exfw.pytest_framework.core.config_loader import load_testbed_devices
from ..dynamic_pytest.config import DynamicProcessingConfig, load_runner_processing_config
from exfw.pytest_framework.core.runtime import DeviceSpec
from .batch import batch_directory, read_batch_builds


@dataclass(frozen=True)
class DynamicRunnerConfig:
    """动态模型 runner 配置。"""

    config_path: Path
    project_root: Path
    case_dir: Path
    output_dir: Path
    rounds: int | None = None
    processing: DynamicProcessingConfig = DynamicProcessingConfig()
    generate_report: bool = True
    model: str | None = None
    system_version: str | None = None


@dataclass(frozen=True)
class DynamicRunnerTask:
    """一个 testbed 对应一个 pytest 子任务。"""

    testbed_name: str
    main_serial: str
    output_dir: Path
    model: str | None = None
    system_version: str | None = None


def load_dynamic_runner_plan(
    config_path: str | Path,
) -> tuple[DynamicRunnerConfig, list[DynamicRunnerTask]]:
    """读取 project.yaml，生成动态模型 runner 执行计划。"""

    resolved_config_path = Path(config_path).expanduser().resolve()
    project_config = load_project_config(resolved_config_path)
    project_root = resolved_config_path.parent

    test_models = project_config.get("test_models") or {}

    if not isinstance(test_models, dict):
        raise TypeError("配置中的 test_models 必须是映射对象。")

    dynamic_model_config = test_models.get("dynamic_model") or {}

    if not isinstance(dynamic_model_config, dict):
        raise TypeError("配置中的 test_models.dynamic_model 必须是映射对象。")

    runner_config = dynamic_model_config.get("runner") or {}

    if not isinstance(runner_config, dict):
        raise TypeError("配置中的 test_models.dynamic_model.runner 必须是映射对象。")

    if "test_path" in runner_config:
        raise ValueError("请将 runner.test_path 改为 runner.case_dir，并指定用例目录。")
    raw_case_dir = runner_config.get("case_dir", "tests/dynamic")
    if not isinstance(raw_case_dir, str) or not raw_case_dir.strip():
        raise ValueError("runner.case_dir 必须是非空的用例目录路径。")
    case_dir = resolve_project_path(project_root, raw_case_dir)
    if not case_dir.is_dir():
        raise ValueError(f"runner.case_dir 必须指向已存在的用例目录：{case_dir}")

    raw_output_dir = runner_config.get("output_dir", "outputs")
    if not isinstance(raw_output_dir, str) or not raw_output_dir.strip():
        raise ValueError("test_models.dynamic_model.runner.output_dir 必须是非空路径。")

    if "test_name" in runner_config:
        raise ValueError("runner.test_name 已更名为可选的 runner.name，删除该项可使用设备版本号。")
    name = runner_config.get("name")
    if name is not None and (
        not isinstance(name, str) or not name.strip() or name != name.strip()
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name.endswith(".")
        or PureWindowsPath(name).is_reserved()
    ):
        raise ValueError("test_models.dynamic_model.runner.name 必须是有效的目录名称。")

    generate_report = runner_config.get("generate_report", True)
    if not isinstance(generate_report, bool):
        raise TypeError("test_models.dynamic_model.runner.generate_report 必须是布尔值。")

    rounds = runner_config.get("rounds")
    if rounds is not None:
        if not isinstance(rounds, int) or rounds < 1:
            raise ValueError("test_models.dynamic_model.runner.rounds 必须为空或大于等于 1 的整数。")

    processing = load_runner_processing_config(dynamic_model_config)
    main_devices = _load_main_devices(project_config)
    builds = read_batch_builds(main_devices, name)
    models = {model for model, _ in builds.values()}
    versions = {version for _, version in builds.values()}
    model = models.pop() if len(models) == 1 else None
    version = versions.pop() if len(versions) == 1 else None
    output_dir = batch_directory(resolve_project_path(project_root, raw_output_dir), model or "mixed_models", version or "", name)
    config = DynamicRunnerConfig(
        config_path=resolved_config_path,
        project_root=project_root,
        case_dir=case_dir,
        output_dir=output_dir,
        rounds=rounds,
        processing=processing,
        generate_report=generate_report,
        model=model,
        system_version=version or None,
    )
    return config, [
        DynamicRunnerTask(bed, main_devices[bed].serial, output_dir / bed, model, version or None)
        for bed, (model, version) in builds.items()
    ]


def _load_main_devices(project_config: dict[str, Any]) -> dict[str, DeviceSpec]:
    testbeds = project_config.get("testbeds")

    if not isinstance(testbeds, dict) or not testbeds:
        raise ValueError("配置中必须包含非空 testbeds 映射。")

    main_devices = {}
    seen_output_names = {"runner.log", "task_result.json", "execution_report.html", "performance_report.xlsx"}
    assigned_serials: dict[str, str] = {}

    for testbed_name in testbeds:
        if not isinstance(testbed_name, str) or not testbed_name:
            raise ValueError("testbeds 的 key 必须是非空字符串。")

        output_dir = build_session_output_dir(Path(), testbed_name)
        name_key = output_dir.name.casefold()
        if name_key in seen_output_names:
            raise ValueError(f"测试床输出目录名称冲突：{testbed_name}")
        seen_output_names.add(name_key)

        specs = load_testbed_devices(project_config, testbed_name)
        main = next((spec for spec in specs if spec.name == "main"), None)
        if main is None:
            raise ValueError(f"动态模型 runner 要求测试床 {testbed_name} 必须包含 name=main 的设备。")
        for spec in specs:
            if spec.serial in assigned_serials:
                raise ValueError(
                    f"并行测试床 {assigned_serials[spec.serial]} 和 {testbed_name} 使用了同一设备：{spec.serial}"
                )
            assigned_serials[spec.serial] = testbed_name
        main_devices[testbed_name] = main

    return main_devices
