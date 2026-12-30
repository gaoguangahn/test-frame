"""逐层汇总 IOMeasure 的慢读次数和总读次数。"""
from ..rows import summary_row
from ..statistics import rate

_LAYERS = (("fs", "FS"), ("blk", "Block"), ("scsi", "Scsi"))


def process_all_io_measure_data(io_measure_data):
    summary_data = {}
    all_records = []

    for item in io_measure_data or []:
        result = item.get("result") or item.get("data") or {}

        record = {
            "sn": item.get("serial", ""),
            "loop": item.get("round", ""),
            "log_name": item.get("log_name", ""),
        }
        record.update(result)
        all_records.append(record)

        # 比例的分子和分母必须来自同一批有效记录。
        for layer, _ in _LAYERS:
            total = result.get(f"Latency-{layer}.read_cnt")
            slow = result.get(f"Latency-{layer}.read(>16ms)")
            if total is None or slow is None:
                continue
            for key, value in ((f"{layer}-read-all", total), (f"{layer}-read-16", slow)):
                summary_data[key] = summary_data.get(key, 0) + value

    return {
        "sheets_data": {"measure_data": all_records},
        "summary_data": {"measure_summary": summary_data},
    }


def io_measure_log(summary_data):
    measure = summary_data.get("measure_summary") or {}
    rows = []
    for layer, title in _LAYERS:
        slow = measure.get(f"{layer}-read-16")
        total = measure.get(f"{layer}-read-all")
        ratio = rate(slow, total, ndigits=6) if slow is not None else ("-", "-")
        rows.append(summary_row("IO微观指标", f"{title}层Read(>16ms)比例", *ratio))
    return rows
