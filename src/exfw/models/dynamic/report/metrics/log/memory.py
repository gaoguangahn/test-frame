"""用例内存快照、轮次内存日志和内存汇总。"""
from collections import defaultdict

from ..rows import snapshot_numbers, summary_row
from ..statistics import avg_and_std
from .jank_log import jank_log_summary

MEMINFO = ("MemAvailable", "MemFree", "Active(anon)", "Inactive(anon)", "Active(file)", "Inactive(file)", "Slab")
WORKINGSET = ("workingset_refault_anon", "workingset_refault_file")
KSWAPD = ("kswapd_high_wmark_hit_quickly", "kswapd_low_wmark_hit_quickly")


def process_all_memory_data(proc_memory_data, dumpsys_meminfo_data, jank_log_data):
    """第 10 页按用例展示快照，第 11 页合并同一设备同一轮次的内存日志。"""
    proc_data, proc_summary = _proc_snapshots(proc_memory_data)
    dumpsys_data = [
        {
            "sn": item.get("serial", ""),
            "loop": item.get("round", ""),
            "log_name": item.get("log_name", ""),
            **(item.get("data") or {}),
        }
        for item in dumpsys_meminfo_data or []
    ]
    jank_data, jank_summary = jank_log_summary(jank_log_data)
    merged = {}
    for item in dumpsys_data + jank_data:
        key = (item.get("sn"), item.get("loop"))
        merged.setdefault(key, {}).update(item)

    return {
        "sheets_data": {
            "proc_data": proc_data,
            "memory_log_data": list(merged.values()),
            "jank_data": jank_data,
        },
        "summary_data": {
            "proc_summary": proc_summary,
            "dumpsys_data": dumpsys_data,
            "jank_summary": jank_summary,
        },
    }


def _proc_snapshots(memory_log_list):
    """每个快照保留一个采样位置，汇总时按指标排除缺测值。"""
    if not memory_log_list:
        return [], {}

    metric_keys = {
        **{f"/proc/meminfo.{name}": name for name in MEMINFO},
        **{f"/proc/vmstat.{name}": name for name in WORKINGSET + KSWAPD},
    }

    summary_data = {v: [] for v in metric_keys.values()}
    records_by_case = defaultdict(list)

    for item in memory_log_list:
        item = item or {}
        result = item.get("result") or item.get("data") or {}

        record = {
            "sn": item.get("serial", ""),
            "loop": item.get("round", ""),
            "case": item.get("case") or item.get("case_name", ""),
            "stage": item.get("stage") or "",
        }
        record.update(snapshot_numbers(result))
        case_key = (record["sn"], record["loop"], item.get("case_id") or record["case"])
        records_by_case[case_key].append(record)

        for raw_key, metric_name in metric_keys.items():
            value = result.get(raw_key)
            try:
                summary_data[metric_name].append(float(value))
            except (TypeError, ValueError):
                summary_data[metric_name].append(None)

    # 文件名排序会把 end 放在 start 前面，明细按采集阶段展示同一用例的行。
    all_records = [
        record
        for snapshots in records_by_case.values()
        for record in sorted(snapshots, key=lambda item: item["stage"] == "end")
    ]
    return all_records, summary_data


def memory_misc_log(summary_data):
    """沿用快照口径，meminfo 均值换算为 MB，workingset 取均值，kswapd 求和。"""
    scene = "Memory微观指标"
    samples = {
        metric: [value for value in values if value is not None]
        for metric, values in (summary_data.get("proc_summary") or {}).items()
    }
    rows = []
    for key in MEMINFO:
        values = samples.get(key)
        value = label = "-"
        if values:
            mean, _ = avg_and_std(values)
            value, label = round(mean / 1024, 2), f"{mean} / 1024"
        rows.append(summary_row(scene, f"{key} 均值", value, label))
    for key in WORKINGSET:
        mean, _ = avg_and_std(samples.get(key))
        rows.append(summary_row(scene, f"{key} 均值", mean))
    for key in KSWAPD:
        values = samples.get(key)
        rows.append(summary_row(scene, f"{key} 累加值", sum(values) if values else "-"))
    return rows
