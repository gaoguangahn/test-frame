"""启退和输入法动效共用的帧间隔统计。"""

from ..rows import summary_row
from ..statistics import count_in_range, rate


FRAME_BUCKETS = (
    ("Number(34~50ms)", 34, 50),
    ("Number(50~84ms)", 50, 84),
    ("Number(84~134ms)", 84, 134),
    ("Number(>134ms)", 134, None),
)


def frame_detail(frames):
    counts = {name: count_in_range(frames, low, high) for name, low, high in FRAME_BUCKETS}
    return {**counts, "Numbers": len(frames), "Frames": str(frames)}


def frame_totals(rows):
    totals = {name: sum(row[name] for row in rows) for name, _, _ in FRAME_BUCKETS}
    totals["Numbers"] = sum(row["Numbers"] for row in rows)
    return totals


def frame_rates(scene, total_time, summary, count, action):
    """按观测时长、对应操作次数分别换算。缺少帧统计时两组均留空。"""
    slight, obvious, serious, worst = (summary.get(key, 0) for key, _, _ in FRAME_BUCKETS)
    counts = (
        ("总卡顿次数（>33ms）", slight + obvious + serious + worst),
        ("轻微卡顿次数（34~50ms）", slight),
        ("明显卡顿次数（50~84ms）", obvious),
        ("严重卡顿次数（>84ms）", serious + worst),
    )
    hours = total_time / 3600 if total_time else 0
    rows = []
    for unit, denominator, multiplier in (("千小时", hours, 1000), (f"百次{action}", count, 100)):
        for title, number in counts:
            value, label = rate(number, denominator, multiplier) if summary else ("-", "-")
            rows.append(summary_row(scene, f"{title}/{unit}", value, label))
    return rows
