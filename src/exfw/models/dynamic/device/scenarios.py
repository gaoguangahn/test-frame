"""动态测试的滑动场景；底层统一执行 slide，场景分别统计。"""
from exfw.aw.device.types import Direction
from ..action_stats import record_action


class DynamicScenarioMixin:
    @record_action
    def swipe(
        self,
        *,
        start: tuple[int, int] | None = None,
        end: tuple[int, int] | None = None,
        direction: Direction | None = None,
        steps: int = 10,
        times: int = 1,
        interval: float = 1.0,
    ):
        """应用内按手指方向或起止坐标滑动。方向和 times 取自用例，未指定间隔时省略 interval（秒）。"""
        self._driver.slide(
            start=start,
            end=end,
            direction=direction,
            steps=steps,
            times=times,
            interval=interval,
        )

    @record_action
    def home_slide(
        self,
        *,
        start: tuple[int, int] | None = None,
        end: tuple[int, int] | None = None,
        direction: Direction | None = None,
        steps: int = 10,
        times: int = 1,
        interval: float = 1.0,
    ):
        """在桌面按手指方向滑动，或提供像素起止点。间隔为秒，次数用 times。"""
        self._driver.slide(
            start=start,
            end=end,
            direction=direction,
            steps=steps,
            times=times,
            interval=interval,
        )

    @record_action
    def hiboard_slide(self, *, direction: Direction, steps: int = 10):
        """滑入或滑出负一屏。"""
        self._driver.slide(direction=direction, steps=steps)

    @record_action
    def home_search_slide(self, *, steps: int = 10):
        """在桌面下拉打开搜索。"""
        self._driver.slide(direction=Direction.DOWN, steps=steps)


    def _slide(self, *, start=None, end=None, direction=None,
               steps: int = 10, times: int = 1, interval: float = 1.0):
        """现有动态用例直接使用的原始滑动入口，不加入场景统计。"""
        return self._driver.slide(
            start=start, end=end, direction=direction,
            steps=steps, times=times, interval=interval,
        )
