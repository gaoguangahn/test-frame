"""按会话、设备和轮次关联 EventsLog 执行窗口，统计 Activity 启动耗时。"""
import statistics
from collections import defaultdict

from ....analyse.engine.log.parsers.logcat.time_util import format_log_time, match_log_time
from ..rows import summary_row
from ..statistics import avg_and_std, count_in_range, range_percent

STARTUP_THRESHOLDS = [
    ("轻微启动慢次数（1~2s）", 1000, 2000),
    ("明显启动慢次数（2~3s）", 2000, 3000),
    ("严重启动慢次数（>=3s）", 3000, None),
]


def _click_thresholds(metric):
    return [
        (f"轻微{metric}次数（155~245ms）", 155, 245),
        (f"明显{metric}次数（245~390ms）", 245, 390),
        (f"严重{metric}次数（>=390ms）", 390, None),
    ]


CLICK_THRESHOLDS = _click_thresholds("延迟")


def _scope(record):
    return record.get("session_key"), record.get("serial"), str(record.get("round"))


def _windows(records, start_key, end_key):
    grouped = defaultdict(list)
    for record in records:
        start, end = record.get(start_key), record.get(end_key)
        if not record.get("serial") or record.get("round") is None:
            continue
        if isinstance(start, (int, float)) and isinstance(end, (int, float)):
            grouped[_scope(record)].append((start, end, record))
    for windows in grouped.values():
        windows.sort(key=lambda window: window[0])
    return grouped


def _match(windows, timestamp):
    if timestamp is None:
        return {}
    return next((record for start, end, record in windows if start <= timestamp <= end), {})


def _event_type(trace_name):
    if "AppLaunch" in trace_name:
        return "startApp"
    if "AppClick" in trace_name or "KbdPopup" in trace_name:
        return "InApp"
    return "unknown"


def _scene(trace, case, timestamp):
    description = trace.get("description")
    if description and description != "unknown":
        return description
    # 用例步骤在读取会话时已按时间排序，最近的已开始步骤即当前步骤。
    if case and timestamp < case["stopped_at"]:
        for step in reversed(case.get("steps", [])):
            if step["timestamp"] <= timestamp:
                return step.get("description") or "unknown"
    return "unknown"


def _event_rows(logs, test_info):
    """未命中窗口的事件保留在明细中，不计入启动或点击统计。"""
    traces = _windows(test_info.get("trace_records", []), "start_time", "end_time")
    cases = _windows(test_info.get("case_records", []), "started_at", "stopped_at")
    rows = []
    for log in logs:
        scope = _scope(log)
        trace_windows = traces.get(scope, [])
        case_windows = cases.get(scope, [])
        windows = case_windows or trace_windows
        for event in log["data"]:
            seconds = event.get("log_time")
            timestamp = match_log_time(seconds, windows[0][0]) if windows and seconds is not None else None
            trace = _match(trace_windows, timestamp)
            case = _match(case_windows, timestamp)
            name = trace.get("trace_name") or ""
            rows.append({
                **event,
                "Time": format_log_time(seconds) if seconds is not None else None,
                "SN": log.get("serial"),
                "Loop": log.get("round"),
                "Case": case.get("case") or trace.get("case") or log.get("case"),
                "Type": _event_type(name),
                "Scene": _scene(trace, case, timestamp),
                "Trace": name,
            })
    return rows


def process_all_events_log_data(events_log_list, app_map, test_info=None):
    rows = _event_rows(events_log_list or [], test_info or {})
    grouped = defaultdict(list)
    values_by_type = {"startApp": [], "InApp": []}
    for row in rows:
        value = row.get("Value")
        if value is None:
            continue
        group = (row["Package"], row["Activity"], row["Type"], row["Scene"])
        grouped[group].append(value)
        if row["Type"] in values_by_type:
            values_by_type[row["Type"]].append(value)

    organized, startup, clicks = [], [], []
    for (package, activity, kind, scene), values in grouped.items():
        average = round(statistics.mean(values), 2)
        std = round(statistics.stdev(values), 2) if len(values) > 1 else 0
        text = ", ".join(map(str, values))
        organized.append({
            "Package": package, "Activity": activity, "Type": kind, "Scene": scene,
            "Number": len(values), "Average": average, "Standard": std, "Values": text,
        })
        if kind not in values_by_type:
            continue
        thresholds = STARTUP_THRESHOLDS if kind == "startApp" else CLICK_THRESHOLDS
        stats = {
            "Activity": activity, "最大值": max(values), "最小值": min(values),
            "标准差": std, "Top Values": text,
            **{label: count_in_range(values, low, high) for label, low, high in thresholds},
        }
        if kind == "startApp":
            startup.append({
                **stats, "Application": (app_map or {}).get(package, ""),
                "启动时长均值ms": average, "启动总次数": len(values),
            })
        else:
            clicks.append({
                **stats, "应用内转场": scene,
                "响应时延均值ms": average, "转场总次数": len(values),
            })

    return {
        "sheets_data": {
            "all_data": rows, "organized_data": organized,
            "startup_data": startup, "click_data": clicks,
        },
        "summary_data": {
            "event_startup_values": values_by_type["startApp"],
            "event_click_values": values_by_type["InApp"],
        },
    }


def startup_spend_log(summary_data):
    scene = "应用启动耗时-log"
    values = summary_data.get("event_startup_values") or []
    total = len(values)
    average, std = avg_and_std(values)
    return [
        summary_row(scene, "应用启动总次数", total or "-"),
        summary_row(scene, "应用启动耗时平均值(ms)", average),
        summary_row(scene, "应用启动耗时标准差", std),
        summary_row(scene, "应用启动耗时大于1.5s比例", *range_percent(values, 1500, None, 1, total)),
        summary_row(scene, "应用启动耗时大于3.0s比例", *range_percent(values, 3000, None, 1, total)),
        *(summary_row(scene, f"{name}/百次启动", *range_percent(values, low, high, 100, total))
          for name, low, high in STARTUP_THRESHOLDS),
    ]


def click_transition_log(summary_data):
    scene = "应用内点击响应-log"
    values = summary_data.get("event_click_values") or []
    total = len(values)
    average, std = avg_and_std(values)
    return [
        summary_row(scene, "新窗口响应总次数", total or "-"),
        summary_row(scene, "新窗口响应平均值(ms)", average),
        summary_row(scene, "新窗口响应标准差", std),
        summary_row(scene, "新窗口响应大于0.3s比例", *range_percent(values, 300, None, 1, total)),
        summary_row(scene, "新窗口响应大于0.6s比例", *range_percent(values, 600, None, 1, total)),
        *(summary_row(scene, f"{name}/百次点击", *range_percent(values, low, high, 100, total))
          for name, low, high in _click_thresholds("响应延迟")),
    ]
