"""动态模型自己的 YAML 字段和本次执行实际启用的阶段。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Self

from pydantic import PositiveInt, field_validator

from exfw.project_config import ConfigModel, ExecutionConfig, ModelSettings, NonBlank
from exfw.pytest_framework.core.config_loader import Testbed, TestbedConfig
from exfw.pytest_framework.core.runtime import DeviceSpec
from .analyse.profile import AnalysisProfile, load_analysis_profile
from .capture.profile import CaptureProfile, load_capture_profile


@dataclass(frozen=True)
class ServiceConfig:
    """本次启动已校验的服务配置。None 表示不启动相应服务。"""

    capture: CaptureProfile | None
    analysis: AnalysisProfile | None
    upload_url: str | None


class StepConfig(ConfigModel, frozen=True):
    screenshot: bool = True


class StageConfig(ConfigModel, frozen=True):
    enabled: bool = True


class UploadConfig(ConfigModel, frozen=True):
    enabled: bool = False
    remote_output_dir: NonBlank | None = None

    @field_validator("remote_output_dir")
    @classmethod
    def absolute_remote_root(cls, value: str | None) -> str:
        if not value or not PureWindowsPath(value).is_absolute() or ".." in PureWindowsPath(value).parts:
            raise ValueError("请填写不含 .. 的 Windows 绝对路径或省略该字段")
        return value

    def report_directory(self, task_dir: Path) -> str | None:
        """共享目录由报告端访问，执行机只拼接任务名。"""
        if not self.enabled:
            return None
        if self.remote_output_dir:
            return str(PureWindowsPath(self.remote_output_dir) / task_dir.name)
        return str(task_dir.resolve())


class RunnerSettings(ConfigModel, frozen=True):
    case_dir: NonBlank | None = None
    generate_report: bool = True

    @field_validator("case_dir")
    @classmethod
    def check_case_dir(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("请填写用例目录或省略该字段")
        return value


class DynamicModelConfig(ConfigModel, frozen=True):
    steps: StepConfig = StepConfig()
    capture: StageConfig = StageConfig()
    analysis: StageConfig = StageConfig()
    upload: UploadConfig = UploadConfig()
    runner: RunnerSettings = RunnerSettings()

    def prepare(self) -> ServiceConfig:
        """执行前检查启用的服务，不连接设备、创建目录或启动后台线程。"""
        capture = load_capture_profile() if self.capture.enabled else None
        analysis = load_analysis_profile() if capture is not None and self.analysis.enabled else None
        upload_url = None
        if self.upload.enabled:
            from .upload.service import load_server_url

            upload_url = load_server_url()
        return ServiceConfig(capture, analysis, upload_url)

    def for_debug(self) -> Self:
        off = StageConfig(enabled=False)
        return self.model_copy(update={"capture": off, "analysis": off, "upload": UploadConfig()})


class DynamicExecution(ExecutionConfig, frozen=True):
    rounds: PositiveInt = 1


class DynamicModels(ModelSettings, frozen=True):
    dynamic_model: DynamicModelConfig = DynamicModelConfig()


class DynamicProject(TestbedConfig, frozen=True):
    execution: DynamicExecution = DynamicExecution()
    test_models: DynamicModels = DynamicModels()

    @staticmethod
    def _require_main(name: str, bed: Testbed) -> DeviceSpec:
        for spec in bed.specs:
            if spec.name == "main":
                return spec
        raise ValueError(f"测试床 {name} 必须包含 name=main 的设备")

    def main_device_spec(self, bed_name: str) -> DeviceSpec:
        """直接运行 pytest 时只要求所选床有主设备。"""
        return self._require_main(bed_name, self.testbeds[bed_name])
