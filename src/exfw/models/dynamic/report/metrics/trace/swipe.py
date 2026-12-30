"""滑动卡顿明细及按用例、应用和 Activity 的分组统计。"""
from collections import defaultdict

from ..statistics import count_in_range


def process_all_swipe_data(swipe_data):
    details = [_swipe_detail(record) for record in swipe_data if record]
    groups = defaultdict(list)
    totals = []
    for row in details:
        jank = round(row["_raw_total_jank"], 2)
        groups[row["Case"], row["Package"], row["Activity"]].append(jank)
        totals.append(jank)

    summary = [
        {
            "Case": case, "Package": package, "Activity": activity,
            "SlideNumbers": len(values),
            "Number(25~58ms)": count_in_range(values, 25, 58),
            "Number(58~84ms)": count_in_range(values, 58, 84),
            "Number(84~133ms)": count_in_range(values, 84, 133),
            "Number(>133ms)": count_in_range(values, 133),
            "Top Values": ", ".join(map(str, sorted(values, reverse=True))),
        }
        for (case, package, activity), values in groups.items()
    ]
    return {
        "sheets_data": {"detail": details, "summary": summary},
        "summary_data": {"swipe_jank_all": totals},
    }


def _swipe_detail(record):
    count = record.get("off_count")
    jank = record.get("off_jank", [])
    start = record.get("on_deliver_start", "-")
    trace_start = record.get("trace_start")
    try:
        offset = round((start - trace_start) / 1e9, 2) if trace_start else start
    except (TypeError, ArithmeticError):
        offset = start

    return {
        "SN": record.get("sn", "-"),
        "Loop": record.get("loop", "-"),
        "Case": record.get("case_name", "UNKNOWN"),
        "Activity": record.get("activity", "UNKNOWN"),
        "Package": record.get("package", "UNKNOWN"),
        "Off_avg_fps": record.get("off_avg_fps", "-"),
        "Trace": record.get("trace_name", "-"),
        "Off_Jank": str(jank),
        "SwipeStart": offset,
        "Off_Count": round(float(count), 2) if count is not None else 0.0,
        "_raw_total_jank": sum(pair[1] for pair in jank) if jank else 0.0,
    }
