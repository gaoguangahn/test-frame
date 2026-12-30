"""读取动态批次及设备会话，供执行报告、性能报告和维护工具共用。"""
from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .parsed_store import PARSED_FILENAME, parsed_result_path


@dataclass(frozen=True)
class ResultSession:
    task_dir: Path
    task_id: str | None
    main_serial: str | None
    session_data: dict[str, Any]
    device_info: dict[str, Any]


def _load_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"结果文件根节点必须是对象：{path}")
    return data


def load_task_result(root: str | Path) -> dict[str, Any]:
    manifest = _load_object(Path(root) / "task_result.json")
    if not isinstance(manifest.get("tasks"), list):
        raise ValueError("task_result.json 格式异常：tasks 必须是列表")
    return manifest


def load_session_result(task_dir: str | Path) -> dict[str, Any]:
    return _load_object(Path(task_dir) / "session_result.json")


def load_parsed_rounds(directory: Path, run_id: str | None, filename: str = PARSED_FILENAME) -> list[dict]:
    """默认报告允许部分床没有明细。指定重解析文件时，每床必须读到对应会话的结果。"""
    path = parsed_result_path(directory, filename)
    try:
        data = _load_object(path)
        if run_id and data.get("local_run_id") != run_id:
            raise ValueError(f"解析结果与本次会话不匹配：{path}")
        rounds = data.get("rounds")
        if not isinstance(rounds, list):
            raise ValueError(f"解析结果缺少有效的轮次列表：{path}")
    except (OSError, ValueError) as error:
        if filename != PARSED_FILENAME:
            raise ValueError(f"读取指定解析文件失败：{path}，{error}") from error
        return []
    return [group for group in rounds if isinstance(group, dict)]


def _load_session(directory: Path, fallback_serial: str | None = None) -> ResultSession | None:
    try:
        data = load_session_result(directory)
    except (OSError, ValueError):
        return None
    try:
        info = _load_object(directory / "main_device_info.json")
    except (OSError, ValueError):
        info = {}
    serial = info.get("serial")
    if not serial and isinstance(data.get("devices"), list):
        serial = next(
            (d.get("serial") for d in data["devices"] if isinstance(d, dict) and d.get("name") == "main"),
            None,
        )
    dynamic = (data.get("extensions") or {}).get("dynamic_model") or {}
    return ResultSession(directory, dynamic.get("task_id"), serial or fallback_serial, data, info)


def iter_batch_sessions(
    root: Path, manifest: dict[str, Any],
) -> Iterator[tuple[dict, Path | None, ResultSession | None]]:
    """只读取清单所列会话。保留未产出结果的设备，供 HTML 展示中断状态。"""
    root = root.resolve()
    old_dir = manifest.get("output_dir")
    original = Path(old_dir) if isinstance(old_dir, str) else None
    batch_id = manifest.get("task_id")
    seen = set()
    for item in manifest["tasks"]:
        if not isinstance(item, dict):
            continue
        value = item.get("output_dir")
        if not isinstance(value, str) or not value:
            yield item, None, None
            continue
        relative = Path(value.replace("\\", "/"))
        # 复制整个旧批次后，清单里的绝对路径应指向副本。
        if original and original.is_absolute() and relative.is_relative_to(original):
            relative = relative.relative_to(original)
        directory = (root / relative).resolve()
        if not directory.is_relative_to(root) or directory in seen:
            continue
        serial = item.get("main_serial")
        session = _load_session(directory, serial)
        if session is not None:
            if batch_id and session.task_id and session.task_id != batch_id:
                continue
            if serial and session.main_serial != serial:
                continue
        seen.add(directory)
        yield item, directory, session


def discover_sessions(
    results_dir: str | Path, *, require_task_id: bool = False,
) -> list[ResultSession]:
    """有清单时严格按批次读取，手工合并的目录只扫描直接子目录。"""
    root = Path(results_dir).resolve()
    if not root.is_dir():
        return []
    if (root / "task_result.json").is_file():
        sessions = (s for _, _, s in iter_batch_sessions(root, load_task_result(root)))
    else:
        sessions = (_load_session(d) for d in sorted(root.iterdir()) if d.is_dir())
    return [
        s for s in sessions if s is not None
        and (not require_task_id or (isinstance(s.task_id, str) and s.task_id))
    ]


def normalize_serial_filter(serial: str | list[str] | tuple[str, ...] | None) -> set[str] | None:
    """规范化报告设备筛选条件。"""

    if serial is None:
        return None

    if isinstance(serial, str):
        return {serial} if serial else None

    serials = {item for item in serial if isinstance(item, str) and item}
    return serials or None


def iter_session_cases(session_data: dict[str, Any]):
    """展开 session 的轮次和用例；产物路径始终相对设备子任务目录。"""
    for round_data in session_data.get("rounds", []):
        if not isinstance(round_data, dict) or not isinstance(round_data.get("cases"), list):
            continue
        for case in round_data["cases"]:
            if not isinstance(case, dict):
                continue
            artifacts = case.get("artifacts") or {}
            yield {**case, "round": round_data.get("round"), "artifact_dir": artifacts.get("case_dir")}
