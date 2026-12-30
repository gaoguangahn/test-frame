"""动态测试的滑动场景；底层统一执行 slide，场景分别统计。"""
from exfw.aw.device import AdbDriver, Direction
from .action_stats import record_action


class DynamicScenarioMixin:
    _driver: AdbDriver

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
        """滑动应用内容或多任务卡片。

        按手指移动方向 direction 或像素起止点 start/end 滑动，steps 为手势步数，
        times 为次数，interval 为秒。例 self.device.swipe(direction=Direction.UP, times=3)。
        成功后按正整数 times 计数；其他 times 值按一次计。直接调用 AW slide 会
        跳过场景统计。动作计数与 Trace 独立，Trace 需要显式采集。
        """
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
        """桌面滑动或上滑搜索。

        单独统计桌面滑动。按手指方向 direction 或像素起止点 start/end 滑动，
        steps 为手势步数，times 为次数，interval 为秒。
        例 self.device.home_slide(direction=Direction.UP)。成功后按正整数 times
        计数，其他 times 值按一次计；直接调用 AW slide 会漏统计，且计数不自动采 Trace。
        """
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
        """进出负一屏。

        按现场确认的手指方向滑动一次，steps 为手势步数。
        例如 self.device.hiboard_slide(direction=Direction.RIGHT)。进出均走此方法，
        两个方向合并统计，成功后每次计一；直接调用 AW slide 会漏统计。
        动作计数不会自动生成 Trace。
        """
        self._driver.slide(direction=direction, steps=steps)

    @record_action
    def home_search_slide(self, *, steps: int = 10):
        """桌面下拉搜索。

        手指方向固定向下，steps 调整手势步数。上滑唤起搜索的设备改用 home_slide。
        成功后计一次；直接调用 AW slide 会跳过场景统计，计数不会自动生成 Trace。
        """
        self._driver.slide(direction=Direction.DOWN, steps=steps)


    def _slide(self, *, start=None, end=None, direction=None,
               steps: int = 10, times: int = 1, interval: float = 1.0):
        """现有动态用例直接使用的原始滑动入口，不加入场景统计。"""
        return self._driver.slide(
            start=start, end=end, direction=direction,
            steps=steps, times=times, interval=interval,
        )
