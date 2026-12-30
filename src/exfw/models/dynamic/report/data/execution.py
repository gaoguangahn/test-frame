"""以设备会话为准汇总执行概况、合并时间线，按报告读取的解析行统计动作。"""
from __future__ import annotations

from math import isfinite
from typing import Any

from ...result.models import capture_manifest
from ...result.reader import ResultSession, iter_session_cases


def _count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return max(int(value), 0)


def _case_window(case: dict, context: dict) -> dict | None:
    started, stopped = case.get("started_at"), case.get("stopped_at")
    if not isinstance(started, (int, float)) or not isinstance(stopped, (int, float)):
        return None
    steps = [
        {"index": step.get("index"), "description": step.get("description", ""), "timestamp": step["timestamp"]}
        for step in case.get("steps", [])
        if isinstance(step, dict) and isinstance(step.get("timestamp"), (int, float))
    ]
    steps.sort(key=lambda step: step["timestamp"])
    return {**context, "started_at": started, "stopped_at": stopped, "steps": steps}


def _trace_records(case: dict, context: dict):
    """已交付的 Trace 和未交付文件的采集区间都参与场景匹配。"""
    dynamic = (case.get("extensions") or {}).get("dynamic_model") or {}
    capture = capture_manifest(dynamic)
    for trace in capture.get("traces", []) + capture.get("trace_intervals", []):
        if isinstance(trace, dict):
            yield {
                **context,
                "trace_name": trace.get("name"),
                "trace_path": trace.get("path"),
                "description": trace.get("description", ""),
                "start_time": trace.get("start_time"),
                "end_time": trace.get("end_time"),
                "duration_seconds": trace.get("duration_seconds"),
                "time_source": trace.get("time_source"),
            }


def summarize_action_stats(case_results: list[dict[str, Any]]) -> dict[str, int]:
    """按本地匹配成功或服务端返回的用例行汇总，保留旧版 app_start 字段的含义。"""
    totals = {
        "total_clicks": 0, "total_swipes": 0, "total_start_app": 0, "total_home": 0,
        "total_panel_opens": 0, "total_home_slides": 0, "total_hiboard_slides": 0,
        "total_home_search_slides": 0,
    }
    for row in case_results:
        stats = row.get("action_stats")
        if not isinstance(stats, dict):
            continue
        totals["total_clicks"] += _count(stats.get("click"))
        totals["total_swipes"] += _count(stats.get("swipe"))
        starts = stats.get("start_app", stats.get("app_start"))
        totals["total_start_app"] += _count(starts) + _count(stats.get("start_pkg"))
        totals["total_home"] += _count(stats.get("home"))
        totals["total_panel_opens"] += _count(stats.get("open_control")) + _count(stats.get("open_notification"))
        totals["total_home_slides"] += _count(stats.get("home_slide"))
        totals["total_hiboard_slides"] += _count(stats.get("hiboard_slide"))
        totals["total_home_search_slides"] += _count(stats.get("home_search_slide"))

    totals["total_start_exit"] = totals["total_start_app"] + totals["total_home"]
    return totals


def build_report_devices(report_tasks: list[ResultSession]) -> dict[str, dict[str, Any]]:
    """从 main_device_info.json 中提取报告需要展示的设备信息。"""

    devices: dict[str, dict[str, Any]] = {}

    for task in report_tasks:
        device_info = task.device_info or {}
        detail = device_info.get("detail") or {}
        serial = task.main_serial or device_info.get("serial")

        if not serial:
            continue

        devices[str(serial)] = {
            "brand": detail.get("brand", ""),
            "model": detail.get("model") or device_info.get("model", ""),
            "system_version": detail.get("system_version", ""),
            "mem_total": detail.get("mem_total", ""),
            "storage_size": detail.get("storage_size", ""),
        }

    return devices


def build_test_info(
    report_tasks: list[ResultSession],
    case_results: list[dict[str, Any]],
    selected_round: int | None,
    source: str,
) -> dict[str, Any]:
    """每个会话遍历一次用例，汇总选中范围内的执行结果和时间线。"""
    total = passed = 0
    trace_records = []
    case_records = []
    for task in report_tasks:
        session_key = task.task_id if source == "server" else str(task.task_dir)
        if selected_round is None:
            summary = task.session_data.get("summary") or {}
            if isinstance(summary, dict):
                total += _count(summary.get("total"))
                passed += _count(summary.get("passed"))

        for case in iter_session_cases(task.session_data):
            if selected_round is not None:
                if case.get("round") != selected_round:
                    continue
                # 单轮用例数取执行结果，缺少时间戳或解析明细的已结束用例也要计入。
                outcome = case.get("outcome") or "pending"
                if outcome != "pending":
                    total += 1
                    passed += outcome == "passed"

            context = {
                "session_key": session_key, "serial": task.main_serial, "round": case.get("round"),
                "case": case.get("case_name"), "case_id": case.get("case_id"), "nodeid": case.get("nodeid"),
            }
            if window := _case_window(case, context):
                case_records.append(window)
            trace_records.extend(_trace_records(case, context))

    trace_records.sort(key=lambda r: (r["serial"] or "", r["round"] or 0, r["case"] or "", r["start_time"] or 0))
    case_records.sort(key=lambda r: (r["serial"] or "", r["round"] or 0, r["started_at"]))

    # 会话只记录总时长，单轮报告也沿用所选设备中最长的会话时长。
    session_durations = [task.session_data.get("duration") for task in report_tasks]
    duration_seconds = max(
        (value for value in session_durations
         if isinstance(value, (int, float)) and not isinstance(value, bool)
         and isfinite(value) and value >= 0),
        default=None,
    )

    return {
        "duration_seconds": duration_seconds,
        "devices": build_report_devices(report_tasks),
        "case_summary": {"total": total, "passed": passed, "pass_rate": round(passed / total, 4) if total else 0},
        "trace_records": trace_records,
        "case_records": case_records,
        "action_stats": summarize_action_stats(case_results),
    }
