"""Trace 文件匹配与单指标解析。每份结果保留文件名、指标名和原始时间边界。"""
import logging
from pathlib import Path
from typing import Any

from .engine import TraceParser
from .profile import TraceMetric

logger = logging.getLogger(__name__)


def trace_jobs(source: str | Path | list[Path] | None, mapping: dict[str, list[TraceMetric]]):
    if source is None:
        return
    if isinstance(source, list):
        paths = source
    else:
        # 只有单文件调用和无清单的历史结果使用路径入口。
        source = Path(source)
        paths = source.rglob("*.pftrace") if source.is_dir() else (source,)
    keys = sorted(mapping, key=len, reverse=True)
    for path in paths:
        if path.suffix.lower() != ".pftrace":
            continue
        for key in keys:
            if key in path.stem:
                for config in mapping[key]:
                    yield path, config
                break


def trace_result(path: Path, config: TraceMetric, *, trace_info=None, data=None, error=None) -> dict[str, Any]:
    return {
        "trace_file": str(path), "trace_name": path.name, "metric": config["metric"],
        "trace_info": trace_info, "success": error is None, "data": data, "error": error,
    }


def _serialize(data):
    def convert(item):
        return item.to_dict() if hasattr(item, "to_dict") else item

    return [convert(item) for item in data] if isinstance(data, list) else convert(data)


def parse_trace_file(path: str | Path, config: TraceMetric, brand: str = "Honor") -> dict[str, Any]:
    """只在指标计算、序列化和 Perfetto 释放全部完成后标记成功。"""
    path = Path(path)
    metric = config["metric"]
    info = None
    try:
        with TraceParser(trace_file=str(path), device_brand=brand) as parser:
            info = {
                "trace_length": parser.trace_length,
                "trace_start": parser.trace_start,
                "trace_end": parser.trace_end,
            }
            result = getattr(parser, metric)(**config.get("params", {}))
            if not result.success:
                error = result.error or "Trace 解析失败"
                logger.warning("Trace 指标解析失败：%s，%s，%s", path, metric, error)
                return trace_result(path, config, trace_info=info, error=error)
            data = _serialize(result.data)
    except Exception as exc:
        logger.exception("Trace 解析异常：%s，%s", path, metric)
        return trace_result(path, config, trace_info=info, error=str(exc))
    return trace_result(path, config, trace_info=info, data=data)
