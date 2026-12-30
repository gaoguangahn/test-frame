"""展开解析明细，按实际指标和采集来源路由到报告。"""
from __future__ import annotations

from collections import defaultdict
from itertools import chain
from typing import Any, Literal

CONTEXT_FIELDS = ("id", "task_id", "serial", "round", "case", "step", "case_id", "nodeid")


def expand_artifact_results(
    case_results: list[dict[str, Any]],
    result_key: Literal["log_result", "trace_result"],
) -> list[dict[str, Any]]:
    """按文件展开用例解析明细，并补齐执行上下文。"""
    rows: list[dict[str, Any]] = []

    for case_result in case_results:
        artifact_results = case_result.get(result_key) or []

        if not isinstance(artifact_results, list):
            artifact_results = [artifact_results]

        context = {field: case_result.get(field) for field in CONTEXT_FIELDS}

        for artifact_result in artifact_results:
            if isinstance(artifact_result, dict):
                # 归属以执行上下文为准，保留原始解析行。
                rows.append({**artifact_result, **context})

    return rows


def route_trace_data_by_metric(
    trace_rows: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """按指标路由 Trace 的每条有效明细。"""
    routed_data: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for trace_row in trace_rows:
        metric = trace_row.get("metric")

        # Trace 解析失败、无指标名时，不能生成有效指标明细。
        if trace_row.get("success") is not True or not metric:
            continue

        data = trace_row.get("data")

        # 约定 data 通常是列表；同时兼容历史数据中可能存在的单个字典。
        if isinstance(data, dict):
            data_items = [data]
        elif isinstance(data, list):
            data_items = data
        else:
            continue

        trace_info = trace_row.get("trace_info") or {}

        base_info = {
            "task_id": trace_row.get("task_id"),
            "serial": trace_row.get("serial"),
            "round": trace_row.get("round"),
            "case": trace_row.get("case"),
            "step": trace_row.get("step"),
            "sn": trace_row.get("serial"),
            "loop": trace_row.get("round"),
            "case_name": trace_row.get("case"),
            "trace_file": trace_row.get("trace_file"),
            "trace_name": trace_row.get("trace_name"),
            "scene": trace_row.get("scene") or "",
            "metric": metric,
            "trace_start": trace_info.get("trace_start"),
            "trace_end": trace_info.get("trace_end"),
            "trace_length": trace_info.get("trace_length"),
        }

        for item in data_items:
            # data 内不是字典的值无法与元数据合并，跳过。
            if not isinstance(item, dict):
                continue

            # 兼容解析器将局部错误记录放在 data 列表中的情形。
            if item.get("error"):
                continue

            payload = {**base_info, **item}

            if metric == "startup_transition" and _is_camera_photo_trace(payload):
                # 拍照只统计响应时间，单独解析出的启动耗时不属于点击样本。
                if payload.get("response_time") in (None, -1):
                    continue
                routed_data["click_transition"].append(
                    _convert_camera_startup_to_click_payload(payload)
                )
                continue

            routed_data[metric].append(payload)

    return dict(routed_data)


def _is_camera_photo_trace(record: dict[str, Any]) -> bool:
    """判断是否为 CameraPhoto 特殊场景的 trace 记录。"""

    trace_name = str(record.get("trace_name") or record.get("trace_file") or "")
    return "CameraPhoto" in trace_name


def _convert_camera_startup_to_click_payload(
    record: dict[str, Any],
) -> dict[str, Any]:
    """将 CameraPhoto 的启动解析结果适配为点击响应报告数据。"""

    converted = dict(record)
    converted["metric"] = "click_transition"
    converted["source_metric"] = record.get("metric", "startup_transition")
    converted["source_result_type"] = "StartupTransitionResult"

    converted["new_process"] = (
        record.get("new_process") or record.get("new_package") or "UNKNOWN"
    )
    converted["new_activity"] = record.get("new_activity") or "UNKNOWN"
    converted["startup_type"] = record.get("startup_type") or "unknown"
    converted["response_time"] = record.get("response_time")
    converted["thread_state"] = (
        record.get("thread_state") or record.get("thread_states") or {}
    )

    return converted


RADAR_METRICS = {"parse_animation_jank", "parse_fling_jank", "parse_fluency_fling_jank"}


def _read_logcat_metric(name, data):
    """只对历史解析文件恢复旧字段，复用引擎的解析及关联逻辑。"""
    if name == "parse_adb_log" and "iaware_res" in data:
        from ...analyse.engine.log.parsers.logcat.adb_log import parse_adb_events

        return parse_adb_events(chain(data["kill_res"], data["startup_res"], data["iaware_res"]))
    if name == "parse_events_log" and data and "Time" in data[0]:
        from ...analyse.engine.log.parsers.logcat.time_util import parse_log_time

        return [{**item, "log_time": parse_log_time(item.get("Time"))} for item in data]
    return data


def route_log_data_by_metric(
    log_rows: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """每份雷达日志只产生一条观测记录，其他日志按指标分开路由。"""
    routed_data: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for log_row in log_rows:
        if log_row.get("success") is not True:
            continue

        result_dict = log_row.get("data")
        if not isinstance(result_dict, dict):
            continue

        # 同时保留新字段和旧报表所使用的字段。
        base_payload = {
            "session_key": log_row.get("session_key"),
            "task_id": log_row.get("task_id"),
            "serial": log_row.get("serial"),
            "round": log_row.get("round"),
            "case": log_row.get("case"),
            "case_id": log_row.get("case_id"),
            "nodeid": log_row.get("nodeid"),
            "step": log_row.get("step"),
            "sn": log_row.get("serial"),
            "loop": log_row.get("round"),
            "case_name": log_row.get("case"),
            "id": log_row.get("id"),
            "log_file": log_row.get("log_file"),
            "log_name": log_row.get("log_name"),
            "stage": log_row.get("stage"),
        }

        radar_result = {}
        for metric_name, metric_data in result_dict.items():
            if metric_data is None or (isinstance(metric_data, dict) and metric_data.get("error")):
                continue

            # 若结果是列表，过滤其中的错误项。
            if isinstance(metric_data, list):
                metric_data = [
                    item
                    for item in metric_data
                    if not (isinstance(item, dict) and item.get("error"))
                ]

                if not metric_data:
                    continue

            if metric_name in RADAR_METRICS:
                radar_result[metric_name] = metric_data
            else:
                routed_data[metric_name].append({
                    **base_payload, "data": _read_logcat_metric(metric_name, metric_data),
                })

        if radar_result:
            routed_data["parse_radar_log"].append({**base_payload, "result": radar_result})

    return dict(routed_data)
