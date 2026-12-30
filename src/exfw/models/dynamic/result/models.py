"""动态模型结果：采集元数据与解析明细独立于服务端协议。"""
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any


def empty_capture() -> dict:
    return {"logs": [], "traces": [], "errors": []}


def capture_manifest(dynamic: dict) -> dict:
    """统一读取轮次和用例清单。只有旧结果可能缺少某类清单，空列表表示没有产物。"""
    capture = dynamic.get("capture", {})
    if "logs" in capture or "traces" in capture:
        return capture

    # 旧格式的轮次日志在 items，用例的日志和 Trace 与 capture 同级。
    manifest = {"errors": []}
    if "logs" in dynamic or "items" in capture:
        manifest["logs"] = []
        for item in dynamic.get("logs", capture.get("items", [])):
            if not item.get("path") or item.get("status") not in ("completed", "partial"):
                continue
            if "logs" not in dynamic:
                # 旧轮次的启动和停止指向同一文件。只收终态，绝对路径按原有轮次目录迁移。
                if item.get("stage") not in ("stop", "collect"):
                    continue
                path = PureWindowsPath(item["path"])
                if path.is_absolute():
                    item = {**item, "path": "/".join(path.parts[-3:])}
            manifest["logs"].append(item)
    if "traces" in dynamic:
        traces = dynamic["traces"]
        manifest["traces"] = [t for t in traces if t.get("available", True)]
        manifest["trace_intervals"] = [t for t in traces if not t.get("available", True)]
    for item in (*dynamic.get("logs", []), *capture.get("items", [])):
        if item.get("error"):
            manifest["errors"].append(item)
    for key, stage in (("error", "collect"), ("save_error", "save")):
        if capture.get(key):
            manifest["errors"].append({"name": "capture", "stage": stage, "error": capture[key]})
    return manifest


@dataclass(frozen=True)
class CapturedLog:
    path: Path
    name: str = ""
    stage: str | None = None


def capture_files(root: Path, capture: dict) -> tuple[list[CapturedLog], list[Path], dict[str, str]]:
    """只展开清单中的相对路径。复制整床结果后也使用当前会话目录。"""
    root = root.resolve()

    def files(entries):
        for item in entries:
            path = (root / item["path"]).resolve()
            if path.is_relative_to(root):
                yield path, item

    logs = [
        CapturedLog(path, item.get("name", ""), item.get("stage"))
        for path, item in files(capture.get("logs", []))
    ]
    traces = list(files(capture.get("traces", [])))
    scenes = {path.name: item.get("description") or "" for path, item in traces}
    return logs, [path for path, _ in traces], scenes


@dataclass
class ParsedCase:
    case_id: str
    nodeid: str
    case_name: str
    log_results: list[dict[str, Any]] = field(default_factory=list)
    trace_results: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ParsedRound:
    round: int
    round_logs: list[dict[str, Any]] = field(default_factory=list)
    cases: list[ParsedCase] = field(default_factory=list)


@dataclass
class ParsedResults:
    local_run_id: str
    schema_version: int = 1
    rounds: list[ParsedRound] = field(default_factory=list)


def analysis_status(logs: list[dict], traces: list[dict]) -> dict[str, Any]:
    """汇总本次日志和 Trace 的解析状态及失败数。"""
    results = logs + traces
    failed = sum(1 for result in results if result.get("success") is False or result.get("error"))
    if not results:
        status = "skipped"
    elif not failed:
        status = "completed"
    else:
        status = "partial" if any(result.get("success") is True for result in results) else "failed"
    return {"status": status, "failed": failed}
