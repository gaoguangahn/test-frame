from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from functools import wraps
from typing import Any

_TRACKED_ACTION_METHODS = {
    "start_app",
    "start_pkg",
    "click",
    "double_click",
    "long_click",
    "swipe",
    "home",
    "home_slide",
    "hiboard_slide",
    "home_search_slide",
    "open_control",
    "open_notification",
}


class ActionStatsRecorder:
    """记录动态模型用例执行过程中的设备动作统计。"""

    def __init__(
        self,
        on_change: Callable[[dict[str, int]], None] | None = None,
    ) -> None:
        self._stats: Counter[str] = Counter()
        self._on_change = on_change

    def record(self, method_name: str, count: int = 1) -> None:
        """累加动作计数。

        method_name 为动作方法名，count 为本次增加的次数。由模型包装器在动作成功后
        调用；用例无需为已包装动作重复计数。计数不自动生成 Trace。
        """

        self._stats[method_name] += count
        self._notify()

    def snapshot(self) -> dict[str, int]:
        """读取动作统计快照。返回方法名到当前累计次数的字典副本。"""

        return dict(self._stats)

    def _notify(self) -> None:
        if self._on_change is not None:
            self._on_change(self.snapshot())


def record_action(action: Callable[..., Any]) -> Callable[..., Any]:
    """只装饰动态设备的方法，成功后按原有场景口径记录，不修改底层驱动。"""
    if action.__name__ not in _TRACKED_ACTION_METHODS:
        raise ValueError(f"未定义统计场景: {action.__name__}")

    @wraps(action)
    def wrapper(device, *args: Any, **kwargs: Any) -> Any:
        result = action(device, *args, **kwargs)
        count = _get_action_count(action.__name__, args, kwargs)
        if count:
            device.action_stats.record(action.__name__, count=count)
        return result

    return wrapper


def _get_action_count(method_name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> int:
    if method_name == "home":
        # 只有手势返回桌面计入退出动效，按键返回可用于用例准备或恢复。
        method = args[0] if args else kwargs.get("method", "key")
        return 1 if method == "swipe" else 0

    if method_name not in {"swipe", "home_slide"}:
        return 1

    times = kwargs.get("times", 1)
    if isinstance(times, int) and times > 0:
        return times

    return 1
