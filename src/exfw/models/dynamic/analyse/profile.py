"""启动前校验文件映射、公开指标方法和 Trace 调用参数。"""
from inspect import signature
from pathlib import Path
from typing import Annotated, Any, NotRequired, TypedDict

from pydantic import AfterValidator

from exfw.project_config import ConfigModel, NonBlank, load_project_config


def _supported_method(name: str, *, trace: bool) -> str:
    from .engine import LogParser, TraceParser

    parser = TraceParser if trace else LogParser
    if name.startswith("_") or not callable(getattr(parser, name, None)):
        raise ValueError(f"解析器不支持指标：{name!r}")
    return name


LogMethod = Annotated[str, AfterValidator(lambda name: _supported_method(name, trace=False))]
TraceMethod = Annotated[str, AfterValidator(lambda name: _supported_method(name, trace=True))]


class TraceMetric(TypedDict):
    metric: TraceMethod
    params: NotRequired[dict[str, Any]]


def _check_params(config: TraceMetric) -> TraceMetric:
    from .engine import TraceParser

    name = config["metric"]
    try:
        # 仅绑定公开方法的参数，校验时无需启动 Perfetto。
        signature(getattr(TraceParser, name)).bind(None, **config.get("params", {}))
    except TypeError as exc:
        raise ValueError(f"指标 {name} 参数错误：{exc}") from exc
    return config


class AnalysisProfile(ConfigModel, frozen=True):
    trace: dict[NonBlank, list[Annotated[TraceMetric, AfterValidator(_check_params)]]]
    log: dict[NonBlank, list[LogMethod]]


def load_analysis_profile(path: Path | None = None) -> AnalysisProfile:
    return load_project_config(path or Path(__file__).with_name("profile.yaml"), AnalysisProfile)
