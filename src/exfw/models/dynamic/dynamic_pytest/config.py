from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DynamicModelStepConfig:
    """动态模型步骤记录配置。"""

    screenshot: bool = True
    picture_dir: str = "pictures"
    filename_max_length: int = 80


@dataclass(frozen=True)
class DynamicProcessingConfig:
    """动态模型的解析和上传开关。"""

    analysis_enabled: bool = True
    upload_enabled: bool = False

    def __post_init__(self) -> None:
        if self.upload_enabled and not self.analysis_enabled:
            raise ValueError("启用动态模型上传时，必须同时启用解析。")


@dataclass(frozen=True)
class DynamicModelConfig:
    """动态模型 pytest 扩展配置。"""

    steps: DynamicModelStepConfig = DynamicModelStepConfig()
    processing: DynamicProcessingConfig = DynamicProcessingConfig()


def load_dynamic_model_config(
    project_config: dict[str, Any], *, processing: DynamicProcessingConfig
) -> DynamicModelConfig:
    """从项目配置中解析动态模型专属配置。"""

    raw_dynamic_config = project_config.get("test_models", {}).get("dynamic_model", {})

    if raw_dynamic_config is None:
        raw_dynamic_config = {}

    if not isinstance(raw_dynamic_config, dict):
        raise TypeError("配置 test_models.dynamic_model 必须是映射对象。")

    raw_steps_config = raw_dynamic_config.get("steps", {})
    if raw_steps_config is None:
        raw_steps_config = {}

    if not isinstance(raw_steps_config, dict):
        raise TypeError("配置 test_models.dynamic_model.steps 必须是映射对象。")

    return DynamicModelConfig(
        processing=processing,
        steps=DynamicModelStepConfig(
            screenshot=_get_bool(raw_steps_config, "screenshot", True),
            picture_dir=_get_str(raw_steps_config, "picture_dir", "pictures"),
            filename_max_length=_get_int(raw_steps_config, "filename_max_length", 80),
        )
    )


def load_runner_processing_config(config: dict[str, Any]) -> DynamicProcessingConfig:
    defaults = DynamicProcessingConfig()
    return DynamicProcessingConfig(
        analysis_enabled=_get_stage_enabled(config, "analysis", defaults.analysis_enabled),
        upload_enabled=_get_stage_enabled(config, "upload", defaults.upload_enabled),
    )


def _get_stage_enabled(config: dict[str, Any], stage: str, default: bool) -> bool:
    stage_config = config.get(stage, {})
    if not isinstance(stage_config, dict):
        raise TypeError(f"配置 test_models.dynamic_model.{stage} 必须是映射对象。")
    enabled = stage_config.get("enabled", default)
    if not isinstance(enabled, bool):
        raise TypeError(f"配置 test_models.dynamic_model.{stage}.enabled 必须是布尔值。")
    return enabled


def _get_bool(config: dict[str, Any], key: str, default: bool) -> bool:
    value = config.get(key, default)

    if not isinstance(value, bool):
        raise TypeError(f"配置 test_models.dynamic_model.steps.{key} 必须是布尔值。")

    return value


def _get_str(config: dict[str, Any], key: str, default: str) -> str:
    value = config.get(key, default)

    if not isinstance(value, str) or not value:
        raise TypeError(
            f"配置 test_models.dynamic_model.steps.{key} 必须是非空字符串。"
        )

    return value


def _get_int(config: dict[str, Any], key: str, default: int) -> int:
    value = config.get(key, default)

    if not isinstance(value, int) or value < 1:
        raise TypeError(f"配置 test_models.dynamic_model.steps.{key} 必须是正整数。")

    return value
