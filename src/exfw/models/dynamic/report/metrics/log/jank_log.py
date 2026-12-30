"""轮次 Jank 日志。lmkd 用于内存日志页，按键卡顿暂不纳入默认报告。"""
from ..rows import summary_row
from ..statistics import rate


def jank_log_summary(jank_log_list):
    if not jank_log_list:
        return [], None

    records = []
    total = 0
    for item in jank_log_list:
        if not item:
            continue
        result = item.get("data", {})
        durations = result.get("type_jank", [])
        total += len(durations)
        records.append({
            "sn": item.get("serial", ""),
            "loop": item.get("round", ""),
            "Numbers": len(durations),
            "Records": ",".join(map(str, durations)),
            **result,
        })
    return records, total


def keyboard_jank_log(total_time, summary_data):
    """输入法按键卡顿，默认报告暂未启用。"""
    scene = "输入法按键卡顿-Jlog"
    count = summary_data.get("jank_summary")
    value = label = "-"
    if count is not None and total_time:
        value, label = rate(count, total_time / 3600, multiplier=1000)
    return [
        summary_row(scene, "总卡顿次数", count if count is not None else "-"),
        summary_row(scene, "总卡顿次数/千小时", value, label),
    ]
