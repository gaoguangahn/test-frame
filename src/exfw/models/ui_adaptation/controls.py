"""比较巡检的控件摘要，忽略临时编号和遍历顺序。"""

from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class ControlSnapshot:
    location: tuple[str | None, str | None, tuple[int, int]]
    controls: Counter[str]


def control_snapshot(observation: dict) -> ControlSnapshot | None:
    size = observation.get("screen_size")
    if not observation.get("tree_available") or not size:
        return None
    location = observation.get("package"), observation.get("activity"), tuple(size)
    controls = Counter(summary.split(" | ", 1)[-1] for summary in observation.get("controls", ()))
    return ControlSnapshot(location, controls)


def control_similarity(previous: ControlSnapshot | None, current: ControlSnapshot | None) -> float:
    if previous is None or current is None or previous.location != current.location:
        return 0.0
    # 用交集除以并集，按出现次数计数，避免把重复控件合并成一个。
    total = (previous.controls | current.controls).total()
    return (previous.controls & current.controls).total() / total if total else 0.0
