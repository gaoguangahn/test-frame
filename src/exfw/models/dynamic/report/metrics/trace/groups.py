"""启动和点击共用的响应分档、分组统计及启动类型口径。"""

from ..rows import summary_row
from ..statistics import avg_and_std, describe, range_percent
from .thread_states import THREAD_STATE_COLUMNS


START_TYPES = ("cold", "warm", "hot")
RESPONSE_BANDS = (
    (155, 245, "155~245ms", "轻微", "-"),
    (245, 390, "245~390ms", "明显", "0/0"),
    (390, None, ">=390ms", "严重", "0/0"),
)


def value_groups(rows, metric, type_column):
    # 第 0 页的响应、耗时只统计冷温热三类，未知类型保留在详情和分组表。
    groups = {kind: [] for kind in START_TYPES}
    for row in rows:
        kind = row[type_column]
        if kind in groups and row[metric] is not None:
            groups[kind].append(row[metric])
    return groups


def type_statistics(groups):
    by_type = [groups.get(kind, []) for kind in START_TYPES]
    values = [v for sample in by_type for v in sample]
    stats = [avg_and_std(sample) for sample in by_type]
    proportions = counts = "-"
    if values:
        proportions = "/".join(str(round(len(sample) / len(values), 2)) for sample in by_type)
        counts = "/".join(str(len(sample)) for sample in by_type)
    mean, std = avg_and_std(values)
    return {
        "values": values, "mean": mean, "std": std,
        "means": "/".join(str(avg) for avg, _ in stats),
        "stds": "/".join(str(std) for _, std in stats),
        "proportions": proportions, "counts": counts,
    }


def response_rows(scene, values, action):
    return [
        summary_row(
            scene, f"{level}响应延迟次数（{label}）/百次{action}",
            *range_percent(values, low, high, 100, len(values)), standard=standard,
        )
        for low, high, label, level, standard in RESPONSE_BANDS
    ]


def statistics_rows(rows, metric):
    """按列独立取样，线程缺测不影响耗时统计。"""
    samples = {
        name: [row[name] for row in rows if row[name] is not None]
        for name in (metric, *THREAD_STATE_COLUMNS)
    }
    if not any(samples.values()):
        return []
    columns = {name: describe(values) for name, values in samples.items()}
    return [
        {"statistics": stat, **{name: stats[stat] for name, stats in columns.items()}}
        for stat in columns[metric]
    ]
