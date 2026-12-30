"""按批次汇总已解析的 ADB 自启和清理事件。"""

from collections import Counter, defaultdict

from ....analyse.engine.log.parsers.logcat.time_util import format_log_time


def _percent(count, total):
    return f"{round(count * 100 / total, 2)}%" if total else "-"


def _find_high_freq_segments(events: list) -> list:
    """仅在单个文件内识别同进程相邻间隔不超过 300 秒、连续至少 5 次的片段。"""
    times = defaultdict(list)
    for event in events:
        if event["timestamp"] is not None:
            times[event["process_name"]].append(event["timestamp"])

    result = []
    for process, timestamps in times.items():
        if len(timestamps) < 5:
            continue
        timestamps.sort()
        segments = []
        begin = 0
        for i in range(1, len(timestamps) + 1):
            if i == len(timestamps) or timestamps[i] - timestamps[i - 1] > 300:
                if i - begin >= 5:
                    segments.append([format_log_time(t) for t in timestamps[begin:i]])
                begin = i
        if segments:
            result.append({"process_name": process, "segments": segments})
    return result


def process_all_adb_log_data(adb_log_list: list):
    """整理 adb log 自启清理数据，返回表格输入和第 0 页汇总数据。"""

    kill_report_data, start_report_data = adb_log_summary(adb_log_list)

    return {
        "sheets_data": {
            "start_cleanup": _build_start_cleanup_data(
                kill_report_data, start_report_data
            ),
        },
        "summary_data": {},
    }


def _build_start_cleanup_data(kill_report_data, start_report_data):
    """构建自启清理 sheet 自定义布局所需的完整数据。"""

    start_summary = start_report_data.get("summary", {})
    kill_summary = kill_report_data.get("summary", {})
    if not start_summary and not kill_summary:
        return {}
    cold_start_num = start_summary.get("cold_start_num", 0)
    warm_start_num = start_summary.get("warm_start_num", 0)

    total_start_num = start_summary.get("total_start_num", 0)
    multi_start_num = start_summary.get("multi_start_num", 0)
    single_start_num = total_start_num - multi_start_num

    return {
        "total_start_num": total_start_num,
        "single_start_num": single_start_num,
        "single_percent": _percent(single_start_num, total_start_num),
        "multi_start_num": multi_start_num,
        "multi_percent": _percent(multi_start_num, total_start_num),
        "cold_start_num": cold_start_num,
        "warm_start_num": warm_start_num,
        "total_iAware_num": cold_start_num + warm_start_num,
        "start_reasons": start_report_data.get("process_details", []),
        "start_high_freq_segments": start_report_data.get("high_freq_segments", []),
        "total_kill_num": kill_summary.get("total_kill_num", 0),
        "total_kill_num_repeat": kill_summary.get("total_kill_num_repeat", 0),
        "repeat_kill_percent": kill_summary.get("repeat_percent", "-"),
        "kill_reason_stats": kill_summary.get("reason_stats", {}),
        "kill_process_reasons": kill_report_data.get("process_details", []),
        "high_freq_kill_segments": kill_report_data.get("high_freq_segments", []),
    }


def adb_log_summary(adb_log_list: list) -> tuple:
    """同一进程的次数按批次合计，高频片段按文件分别计算。"""
    if not adb_log_list:
        return {}, {}

    kills = defaultdict(lambda: {"kill_times": 0, "reasons": set()})
    starts = defaultdict(lambda: {"start_times": 0, "req": set(), "reason": set(), "caller": set()})
    reasons = Counter()
    kill_high_freq, start_high_freq = [], []
    cold_starts = warm_starts = 0
    for file_data in adb_log_list:
        data = file_data["data"]
        kill_events = data["kill_res"]
        start_events = data["startup_res"]
        kill_high_freq.extend(_find_high_freq_segments(kill_events))
        start_high_freq.extend(_find_high_freq_segments(start_events))
        cold_starts += data.get("cold_start_num", 0)
        warm_starts += data.get("warm_start_num", 0)

        for event in kill_events:
            stats = kills[event["process_name"]]
            stats["kill_times"] += 1
            stats["reasons"].add(event["reason"])
            reasons[event["reason"]] += 1

        for event in start_events:
            stats = starts[event["process_name"]]
            stats["start_times"] += 1
            stats["req"].add(event.get("request", event["reason"]))
            if "request" in event:
                stats["reason"].add(event["policy"])
                stats["caller"].add(event["caller"])

    total_kills = sum(reasons.values())
    repeat_kills = sum(d["kill_times"] for d in kills.values() if d["kill_times"] > 1)
    kill_details = [
        {"process_name": name, "kill_times": d["kill_times"], "reasons": sorted(d["reasons"])}
        for name, d in kills.items()
    ]
    kill_details.sort(key=lambda row: row["kill_times"], reverse=True)
    kill_report = {
        "summary": {
            "total_kill_num": total_kills,
            "total_kill_num_repeat": repeat_kills,
            "repeat_percent": _percent(repeat_kills, total_kills),
            "reason_stats": {
                key: {"count": n, "percent": _percent(n, total_kills)}
                for key, n in reasons.items()
            },
        },
        "process_details": kill_details,
        "high_freq_segments": kill_high_freq,
    }

    start_details = [
        {
            "process_name": name,
            "start_times": d["start_times"],
            "req": sorted(d["req"]),
            "reason": sorted(d["reason"]),
            "caller": sorted(d["caller"]),
        }
        for name, d in starts.items()
    ]
    start_details.sort(key=lambda row: row["start_times"], reverse=True)
    start_report = {
        "summary": {
            "total_start_num": sum(d["start_times"] for d in starts.values()),
            "multi_start_num": sum(d["start_times"] for d in starts.values() if d["start_times"] > 1),
            "cold_start_num": cold_starts,
            "warm_start_num": warm_starts,
        },
        "process_details": start_details,
        "high_freq_segments": start_high_freq,
    }
    return kill_report, start_report
