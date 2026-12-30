from pathlib import Path

from ..rows import snapshot_numbers, summary_row
from ..statistics import safe_int

_SECTORS = ("R-sectors", "W-sectors", "discard-sectors")


def get_io_stat_stage(log_name: str) -> str:
    """
    从 IOStat 日志文件名中提取阶段。

    示例：
    - io_stat_start_1788167596.txt -> start
    - io_stat_end_1788167696.txt   -> end
    """
    file_stem = Path(log_name or "").stem.lower()

    if file_stem.startswith("io_stat_start_"):
        return "start"

    if file_stem.startswith("io_stat_end_"):
        return "end"

    return ""


def process_all_io_stat_data(io_stat_list: list):
    """整理 IOStat 数据，返回表格输入和第 0 页汇总数据。"""

    stat_data, stat_summary = io_stat_summary(io_stat_list)

    return {
        "sheets_data": {
            "stat_data": stat_data,
            "stat_summary": stat_summary,
        },
        "summary_data": {
            "io_stat_summary": stat_summary,
        },
    }


def io_stat_summary(io_stat_list: list) -> tuple:
    """
    汇总 IOStat 数据，按 SN 分组计算读写扇区的差值，并展平原始数据供 Excel 导出
    :param io_stat_list: 包含各个文件解析结果的列表
    :return: (展平后的原始数据列表, 汇总统计字典列表)
    """
    sn_groups = {}
    all_records = []
    summary_data = []

    if not io_stat_list:
        return all_records, summary_data

    # 1. 按 SN 分组并找出最早(start)和最晚(end)的记录，同时展平数据
    for item in io_stat_list:
        sn = item.get("serial")
        # 兼容取值
        result = item.get("data") or item.get("result") or {}

        record = {
            "sn": sn,
            "loop": item.get("round", ""),
            "case": item.get("case") or item.get("case_name", ""),
            "stage": item.get("stage") or get_io_stat_stage(item.get("log_name", "")),
        }
        record.update(snapshot_numbers(result))
        all_records.append(record)

        if not sn or not result:
            continue

        ts = result.get("Timestamp")
        if ts is None:
            continue

        if sn not in sn_groups:
            sn_groups[sn] = {"start": result, "end": result}
        else:
            if ts < sn_groups[sn]["start"]["Timestamp"]:
                sn_groups[sn]["start"] = result
            if ts > sn_groups[sn]["end"]["Timestamp"]:
                sn_groups[sn]["end"] = result

    # 2. 计算差值并生成汇总数据
    for sn, rec in sn_groups.items():
        start_rec = rec["start"]
        end_rec = rec["end"]

        # 单个快照只能显示明细，无法计算增量。
        if start_rec is end_rec:
            continue

        row = {"sn": sn}
        for key in _SECTORS:
            start = safe_int(start_rec.get(key))
            end = safe_int(end_rec.get(key))
            row[f"{key}-start"] = start
            row[f"{key}-end"] = end
            row[key] = end - start if start is not None and end is not None else None
        summary_data.append(row)

    return all_records, summary_data


def io_stat_log(summary_data):
    """扇区增量按设备有效值求均值，标签保留各设备原始增量。"""
    stats = summary_data.get("io_stat_summary") or []
    rows = []
    for key in _SECTORS:
        values = [item.get(key) for item in stats]
        valid = [float(value) for value in values if value is not None]
        average = round(sum(valid) / len(valid), 2) if valid else "-"
        label = "/".join(str(value) if value is not None else "-" for value in values)
        rows.append(summary_row("IO微观指标", key, average, label or "-"))
    return rows
