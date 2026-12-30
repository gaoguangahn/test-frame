"""Trace 启动响应、启动耗时及其分组。"""

from collections import defaultdict

from ..rows import summary_row
from ..statistics import count_in_range, describe, range_percent, safe_int
from .context import build_trace_record_index, lookup_trace_description
from .groups import (
    RESPONSE_BANDS,
    START_TYPES,
    response_rows,
    statistics_rows,
    type_statistics,
    value_groups,
)
from .thread_states import state_values, thread_times_ms


def _startup_ms(value):
    """历史解析结果用 -1 表示未取得的启动时间。"""
    value = safe_int(value)
    return None if value == -1 else value


def process_all_startup_data(startup_data, app_map, test_info=None):
    index = build_trace_record_index(test_info)
    details = []
    by_package = defaultdict(list)
    by_activity = defaultdict(list)
    for item in startup_data:
        row = {
            "SN": item.get("serial"),
            "Loop": int(item.get("round", -1)),
            "Case": item.get("case", "UNKNOWN"),
            "Trace": item.get("trace_name"),
            "Scene": lookup_trace_description(item, index),
            "Package": item.get("new_package", "UNKNOWN"),
            "Activity": item.get("new_activity", "UNKNOWN"),
            "StartType": item.get("startup_type", "unknown"),
            "ResponseTime": _startup_ms(item.get("response_time")),
            "SpendTime": _startup_ms(item.get("spend_time")),
            **thread_times_ms(item.get("thread_states") or {}),
        }
        details.append(row)
        by_package[row["Package"]].append(row)
        by_activity[row["Package"], row["Activity"]].append(row)

    spend, spend_by_type = _activity_statistics(by_activity, app_map)
    return {
        "sheets_data": {
            "detail": details,
            "response_summary": _package_statistics(by_package, app_map, "ResponseTime"),
            "spend_summary": spend,
            "spend_type_summary": spend_by_type,
            "spend_package_summary": _package_statistics(by_package, app_map, "SpendTime"),
        },
        "summary_data": {
            "start_response_values": value_groups(details, "ResponseTime", "StartType"),
            "start_spend_values": value_groups(details, "SpendTime", "StartType"),
            "start_states_values": state_values(details),
        },
    }


def _package_statistics(groups, app_map, metric):
    result = []
    for package, rows in groups.items():
        values = [row[metric] for row in rows if row[metric] is not None]
        stats = describe(values)
        item = {
            "Package": package, "Application": app_map.get(package, "UNKNOWN"),
            "Average": stats["Avg"], "Standard": stats["Std"],
            "Max": stats["Max"], "Min": stats["Min"], "Numbers": len(values),
            "Top Values": ", ".join(map(str, sorted(values, reverse=True))) or "-",
        }
        if metric == "ResponseTime":
            for low, high, label, _, _ in RESPONSE_BANDS:
                item[f"Number({label})"] = count_in_range(values, low, high) if values else "-"
        result.append(item)
    return result


def _activity_statistics(groups, app_map):
    """第 3 页和第 3.1 页 all 组共享相同的耗时和线程统计。"""
    spend, spend_by_type = [], []
    for (package, activity), rows in groups.items():
        identity = {
            "Application": app_map.get(package, "UNKNOWN"), "Package": package, "Activity": activity,
        }
        for stats in statistics_rows(rows, "SpendTime"):
            spend.append({**identity, **stats})
            spend_by_type.append({**identity, "StartType": "all", **stats})
        for kind in START_TYPES:
            subset = [row for row in rows if row["StartType"] == kind]
            if subset:
                for stats in statistics_rows(subset, "SpendTime"):
                    spend_by_type.append({**identity, "StartType": kind, **stats})
    return spend, spend_by_type


def startup_response_trace(summary_data):
    scene = "应用启动响应-Trace"
    stats = type_statistics(summary_data.get("start_response_values") or {})
    values = stats["values"]
    return [
        summary_row(scene, "启动响应总次数", len(values) or "-"),
        summary_row(scene, "启动响应平均值(ms)", stats["mean"], standard="85/120"),
        summary_row(scene, "启动响应标准差(ms)", stats["std"]),
        summary_row(scene, "冷/温/热启动响应平均值(ms)", stats["means"]),
        *response_rows(scene, values, "启动"),
    ]


def startup_spend_trace(summary_data):
    scene = "应用启动耗时-Trace"
    stats = type_statistics(summary_data.get("start_spend_values") or {})
    values = stats["values"]
    rows = [
        summary_row(scene, "应用启动次数", len(values) or "-"),
        summary_row(scene, "应用启动耗时平均值(ms)", stats["mean"], standard="540/800"),
        summary_row(scene, "应用冷/温/热启动比例", stats["proportions"], stats["counts"]),
        summary_row(scene, "冷/温/热启动耗时平均值(ms)", stats["means"]),
        summary_row(scene, "应用冷/温/热启动耗时标准差(ms)", stats["stds"]),
    ]
    for low, high, title, standard in (
        (1000, 2000, "轻微启动慢次数（1~2s）/百次启动", "-"),
        (2000, 3000, "明显启动慢次数（2~3s）/百次启动", "0/0.3"),
        (3000, None, "严重启动慢次数（>=3s）/百次启动", "0/0"),
    ):
        value, label = range_percent(values, low, high, 100, len(values))
        rows.append(summary_row(scene, title, value, label, standard))
    return rows
