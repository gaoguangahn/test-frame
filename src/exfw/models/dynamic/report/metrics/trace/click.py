"""Trace 应用内点击响应及其分组。"""

from collections import defaultdict

from ..rows import summary_row
from ..statistics import safe_int
from .context import build_trace_record_index, lookup_trace_description
from .groups import response_rows, statistics_rows, type_statistics, value_groups
from .thread_states import state_values, thread_times_ms


def process_all_click_data(click_transition, test_info=None):
    index = build_trace_record_index(test_info)
    details = []
    groups = defaultdict(list)
    for item in click_transition:
        number = safe_int(item.get("round"))
        row = {
            "SN": item.get("serial", "-"),
            "Loop": number if number is not None else -1,
            "Case": item.get("case", "UNKNOWN"),
            "Trace": item.get("trace_name", "-"),
            "Scene": lookup_trace_description(item, index),
            "Package": item.get("new_process") or "UNKNOWN",
            "Activity": item.get("new_activity") or "UNKNOWN",
            "Type": item.get("startup_type", "unknown"),
            "dur": safe_int(item.get("response_time")),
            **thread_times_ms(item.get("thread_state") or item.get("thread_states") or {}),
        }
        details.append(row)
        groups[row["Package"], row["Activity"], row["Case"]].append(row)

    summary = [
        {"Case": case, "Package": package, "Activity": activity, **stats}
        for (package, activity, case), rows in groups.items()
        for stats in statistics_rows(rows, "dur")
    ]
    return {
        "sheets_data": {"detail": details, "summary": summary},
        "summary_data": {
            "click_spend_values": value_groups(details, "dur", "Type"),
            "click_states_values": state_values(details),
        },
    }


def click_transition_trace(summary_data):
    scene = "应用内点击响应-Trace"
    stats = type_statistics(summary_data.get("click_spend_values") or {})
    values = stats["values"]
    return [
        summary_row(scene, "新窗口响应总次数", len(values) or "-"),
        summary_row(scene, "新窗口响应平均值(ms)", stats["mean"], standard="85/120"),
        summary_row(scene, "新窗口响应冷/温/热比例", stats["proportions"], stats["counts"]),
        summary_row(scene, "新窗口响应冷/温/热平均值(ms)", stats["means"]),
        summary_row(scene, "新窗口响应冷/温/热标准差(ms)", stats["stds"]),
        *response_rows(scene, values, "点击"),
    ]
