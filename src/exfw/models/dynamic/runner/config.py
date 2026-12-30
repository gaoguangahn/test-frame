"""读取动态模型批次配置和各设备的执行计划。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationInfo, field_validator

from exfw.project_config import load_project_config, resolve_project_path
from exfw.pytest_framework.core.config_loader import Testbed
from ..config import DynamicExecution, DynamicModels, DynamicProject
from .batch import read_batch_builds


class RunnerProject(DynamicProject, validate_default=True, frozen=True):
    """批量入口的额外约束。直接 pytest 只选择一张床和命令行指定的用例。"""

    @field_validator("execution")
    @classmethod
    def new_task(cls, execution: DynamicExecution, info: ValidationInfo) -> DynamicExecution:
        if not execution.name:
            raise ValueError("runner 必须指定 execution.name")
        root = (info.context or {}).get("root", Path.cwd())
        output = resolve_project_path(root, execution.output_dir) / execution.name
        if output.exists():
            raise ValueError(f"结果目录已存在，请修改 execution.name：{output}")
        return execution

    @field_validator("test_models")
    @classmethod
    def existing_suite(cls, models: DynamicModels, info: ValidationInfo) -> DynamicModels:
        case_dir = models.dynamic_model.runner.case_dir
        root = (info.context or {}).get("root", Path.cwd())
        if not case_dir or not resolve_project_path(root, case_dir).is_dir():
            raise ValueError(f"test_models.dynamic_model.runner.case_dir 必须指向已存在的用例目录，当前值为 {case_dir!r}")
        return models

    @field_validator("testbeds")
    @classmethod
    def parallel_beds(cls, beds: dict[str, Testbed]) -> dict[str, Testbed]:
        if not beds:
            raise ValueError("runner 至少需要一个测试床")
        names = {"runner.log", "task_result.json", "execution_report.html", "performance_report.xlsx"}
        assigned: dict[str, str] = {}
        for name, bed in beds.items():
            if name.casefold() in names:
                raise ValueError(f"测试床输出目录名称冲突：{name}")
            names.add(name.casefold())
            cls._require_main(name, bed)
            for device in bed.devices:
                if device.serial in assigned:
                    raise ValueError(f"并行测试床 {assigned[device.serial]} 和 {name} 使用了同一设备：{device.serial}")
                assigned[device.serial] = name
        return beds


@dataclass(frozen=True)
class DynamicRunnerConfig:
    """动态模型 runner 配置。"""

    config_path: Path
    project_root: Path
    case_dir: Path
    output_dir: Path
    rounds: int = 1
    analysis_enabled: bool = True
    upload_url: str | None = None
    generate_report: bool = True
    report_name: str | None = None
    task_id: str = field(default_factory=lambda: uuid4().hex)
    model: str | None = None
    system_version: str | None = None
    result_dir: str | None = None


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
    project = load_project_config(resolved_config_path, RunnerProject)
    project_root = resolved_config_path.parent
    execution = project.execution
    settings = project.test_models.dynamic_model
    runner = settings.runner
    assert execution.name and runner.case_dir
    case_dir = resolve_project_path(project_root, runner.case_dir)
    output_dir = resolve_project_path(project_root, execution.output_dir) / execution.name
    services = settings.prepare()
    main_devices = {name: project.main_device_spec(name) for name in project.testbeds}
    builds = read_batch_builds(main_devices)
    models = {model for model, _ in builds.values()}
    versions = {version for _, version in builds.values()}
    model = models.pop() if len(models) == 1 else None
    if services.upload_url is not None and not model:
        raise ValueError("报告上传要求同一批次使用相同型号，请按型号分批执行或关闭上传。")
    version = versions.pop() if len(versions) == 1 else None
    config = DynamicRunnerConfig(
        config_path=resolved_config_path,
        project_root=project_root,
        case_dir=case_dir,
        output_dir=output_dir,
        rounds=execution.rounds,
        analysis_enabled=services.analysis is not None,
        upload_url=services.upload_url,
        generate_report=runner.generate_report,
        report_name=output_dir.name,
        result_dir=settings.upload.report_directory(output_dir),
        model=model,
        system_version=version or None,
    )
    return config, [
        DynamicRunnerTask(bed, main_devices[bed].serial, output_dir / bed, model, version or None)
        for bed, (model, version) in builds.items()
    ]
