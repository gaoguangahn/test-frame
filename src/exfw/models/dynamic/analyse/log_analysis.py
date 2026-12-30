"""按采集项选择指标，同一文件内的指标共享解析上下文。"""
import logging
from pathlib import Path
from typing import Any

from ..result.models import CapturedLog
from .engine import LogParser

logger = logging.getLogger(__name__)
_SUFFIXES = {".log", ".txt", ".bd"}
# 仅单文件调用和缺少采集名称的历史记录需要识别文件名。
_FILE_KEYS = {
    "dumpsys_meminfo": "dumpsysmeminfo", "radar": "actionstats",
    "jank_log": "jankraw", "adb_log": "adblog", "events_log": "eventslog",
}


def log_jobs(source: str | Path | list[CapturedLog] | list[Path] | None, mapping: dict[str, list[str]]):
    if source is None:
        return
    if isinstance(source, list):
        files = source
    else:
        source = Path(source)
        files = (p for p in source.iterdir() if p.is_file()) if source.is_dir() else (source,)
    for entry in files:
        log = entry if isinstance(entry, CapturedLog) else CapturedLog(entry)
        if log.name:
            metrics = mapping.get(log.name)
        else:
            if log.path.suffix.lower() not in _SUFFIXES:
                continue
            name = log.path.name.lower()
            metrics = next((
                names for key, names in mapping.items() if _FILE_KEYS.get(key, key.lower()) in name
            ), None)
        if metrics:
            yield log, metrics


def log_result(log: CapturedLog, metrics: list[str], *, data=None, error=None) -> dict[str, Any]:
    result = {
        "log_file": str(log.path), "log_name": log.path.name, "metrics": metrics,
        "success": bool(data), "data": data, "error": error,
    }
    if log.stage:
        result["stage"] = log.stage
    elif not log.name:
        prefix, _, stage = log.path.stem.rpartition("_")
        if prefix == "proc_memory" and stage in ("start", "end"):
            result["stage"] = stage
    return result


def parse_log_file(path: str | Path | CapturedLog, metrics: list[str], brand: str = "Honor") -> dict[str, Any]:
    """文件级异常返回 data=None。单项失败不丢弃同一文件中其他指标的结果。"""
    log = path if isinstance(path, CapturedLog) else CapturedLog(Path(path))
    data = {}
    errors = []
    try:
        with LogParser(file_path=str(log.path), device_brand=brand) as parser:
            for metric in metrics:
                try:
                    result = getattr(parser, metric)()
                    if result.success:
                        data[metric] = result.data
                    else:
                        errors.append(f"{metric}: {result.error or 'Log 解析失败'}")
                except Exception as exc:
                    errors.append(f"{metric}: {exc}")
    except Exception as exc:
        logger.exception("日志文件解析异常：%s", log.path)
        return log_result(log, metrics, error=str(exc))

    error = "；".join(errors) or None
    if error:
        logger.warning("日志指标解析失败：%s，%s", log.path, error)
    return log_result(log, metrics, data=data, error=error)
