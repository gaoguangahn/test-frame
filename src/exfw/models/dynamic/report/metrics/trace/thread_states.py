"""解析结果以 ns 保存线程时长，报告使用 ms，在展示时保留两位小数。"""

from ..rows import summary_row
from ..statistics import avg_and_std, safe_int


THREAD_STATE_COLUMNS = (
    "running_dur_ms",
    "runnable_dur_ms",
    "interruptible_sleep_dur_ms",
    "uninterruptible_sleep_dur_ms",
    "uninterruptible_io_sleep_dur_ms",
    "uninterruptible_non_io_sleep_dur_ms",
)


def thread_times_ms(states):
    result = {}
    for column in THREAD_STATE_COLUMNS:
        ns = safe_int(states.get(column.removesuffix("_ms") + "_ns"))
        result[column] = ns / 1_000_000 if ns is not None else None
    return result


def state_values(rows):
    """微观指标独立取样，保留启动类型未知的实测线程数据。"""
    return {
        column: [row[column] for row in rows if row[column] is not None]
        for column in THREAD_STATE_COLUMNS
    }


def _thread_summary(scene, samples):
    labels = {
        "running_dur_ms": "running",
        "runnable_dur_ms": "runnable",
        "uninterruptible_sleep_dur_ms": "uninterruptible_sleep",
        "interruptible_sleep_dur_ms": "interruptible_sleep",
        "uninterruptible_io_sleep_dur_ms": "io_sleep",
        "uninterruptible_non_io_sleep_dur_ms": "non_io_sleep",
    }
    rows = []
    for column, label in labels.items():
        values = samples.get(column)
        result = "-/-"
        if values:
            avg, std = avg_and_std(values)
            result = f"{avg:.2f}/{std:.2f}"
        rows.append(summary_row(scene, f"mt.{label}_dur 均值/标准差(ms)", result))
    return rows


def startup_misc_trace(summary_data):
    return _thread_summary("应用启动微观指标", summary_data.get("start_states_values") or {})


def click_misc_trace(summary_data):
    return _thread_summary("应用内点击微观指标", summary_data.get("click_states_values") or {})
