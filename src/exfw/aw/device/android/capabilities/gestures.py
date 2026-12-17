"""Android 手势执行与参数校验，连续滑动失败时保留具体次数和坐标。"""
import math
import time
from collections.abc import Sequence

from ...errors import InvalidArgumentError, OperationError
from ...types import Direction, Point, TouchSegment
from .base import AndroidCapability


class GesturesCapability(AndroidCapability):
    """通用滑动和拖动，不附加动态测试场景。"""

    @staticmethod
    def _point(value) -> tuple[int, int]:
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise InvalidArgumentError("point must contain x and y")
        if any(
            isinstance(item, bool)
            or not isinstance(item, (int, float))
            or not math.isfinite(item)
            or item < 0
            for item in value
        ):
            raise InvalidArgumentError(
                "coordinates must be finite non-negative numbers"
            )
        return round(value[0]), round(value[1])

    @staticmethod
    def _positive(value, name: str) -> float:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value <= 0
        ):
            raise InvalidArgumentError(f"{name} must be a positive finite number")
        return float(value)

    @classmethod
    def _segments(cls, segments: Sequence[TouchSegment]):
        if not isinstance(segments, (list, tuple)) or not segments:
            raise InvalidArgumentError("touch path must contain at least one segment")
        result = []
        for segment in segments:
            if not isinstance(segment, (list, tuple)) or len(segment) != 3:
                raise InvalidArgumentError(
                    "each segment must contain start, end and duration"
                )
            start, end = cls._point(segment[0]), cls._point(segment[1])
            duration = cls._positive(segment[2], "duration")
            if result and result[-1][1] != start:
                raise InvalidArgumentError("adjacent touch segments must be continuous")
            result.append((start, end, duration))
        return result

    def touch_path(
        self, segments: Sequence[TouchSegment], *, interval: float = 0.01
    ) -> None:
        """像素坐标轨迹；每段为 (start, end, seconds)，同点表示停留。

        整条轨迹只按下一次并在结束时抬起。时间按单调时钟控制，
        插值间隔不含 RPC 延迟，不保证实验室级的精确时序。
        """
        path = self._segments(segments)
        interval = self._positive(interval, "interval")
        width, height = self.connection.refresh_screen_size()
        if any(
            x >= width or y >= height for start, end, _ in path for x, y in (start, end)
        ):
            raise InvalidArgumentError("touch point is outside the current display")
        touch = self.device.touch
        position = path[0][0]
        failed = False
        try:
            touch.down(*position)
            for start, end, duration in path:
                started = time.monotonic()
                while True:
                    remaining = duration - (time.monotonic() - started)
                    if remaining <= 0:
                        if start != end and position != end:
                            position = end
                            touch.move(*position)
                        break
                    time.sleep(min(remaining, interval) if start != end else remaining)
                    if start != end:
                        fraction = min((time.monotonic() - started) / duration, 1.0)
                        position = tuple(
                            round(a + (b - a) * fraction) for a, b in zip(start, end)
                        )
                        touch.move(*position)
        except BaseException:
            failed = True
            raise
        finally:
            try:
                touch.up(*position)
            except Exception:
                if not failed:
                    raise
                self.logger.exception("释放轨迹触点失败")

    def multi_touch(
        self, paths: Sequence[tuple[Point, Point]], *, duration: float = 0.5
    ) -> None:
        """同步执行每根手指的直线轨迹；当前 UIAutomator 后端支持两指。

        paths 为 [(start1, end1), (start2, end2)]；不分解成独立单指操作。
        任意数量触点及多段轨迹需要手机端支持，当前明确拒绝。
        """
        if not isinstance(paths, (list, tuple)) or len(paths) != 2:
            raise InvalidArgumentError(
                "current UIAutomator backend requires exactly two touch paths"
            )
        points = []
        for path in paths:
            if not isinstance(path, (list, tuple)) or len(path) != 2:
                raise InvalidArgumentError(
                    "each multi-touch path must contain start and end"
                )
            points.append((self._point(path[0]), self._point(path[1])))
        duration = self._positive(duration, "duration")
        width, height = self.connection.refresh_screen_size()
        if any(x >= width or y >= height for path in points for x, y in path):
            raise InvalidArgumentError("touch point is outside the current display")
        (start1, end1), (start2, end2) = points
        if not self.device().gesture(
            start1, start2, end1, end2, steps=max(1, round(duration / 0.005))
        ):
            raise OperationError(f"双指手势失败，轨迹={points}，时长={duration}s")

    def _pinch(
        self,
        outward: bool,
        *,
        center: Point | None,
        radius: float | None,
        percent: float,
        duration: float,
    ) -> None:
        percent = self._positive(percent, "percent")
        if percent > 100:
            raise InvalidArgumentError("percent must not exceed 100")
        width, height = self.connection.refresh_screen_size()
        center = self._point(
            center if center is not None else (width // 2, height // 2)
        )
        available = min(center[0], width - 1 - center[0])
        radius = self._positive(
            radius if radius is not None else available * 0.7, "radius"
        )
        if radius < 1:
            raise InvalidArgumentError("pinch radius must be at least one pixel")
        far = ((center[0] - radius, center[1]), (center[0] + radius, center[1]))
        # 两个触点保留至少两个像素的间距，避免 percent=100 时重合。
        near_radius = max(1.0, radius * (1 - percent / 100))
        near = (
            (center[0] - near_radius, center[1]),
            (center[0] + near_radius, center[1]),
        )
        if outward:
            self.multi_touch(list(zip(near, far)), duration=duration)
        else:
            self.multi_touch(list(zip(far, near)), duration=duration)

    def pinch_in(
        self,
        *,
        center: Point | None = None,
        radius: float | None = None,
        percent: float = 80,
        duration: float = 0.5,
    ) -> None:
        """两指向中心收拢；percent 为缩小外侧半径的百分比。"""
        self._pinch(
            False, center=center, radius=radius, percent=percent, duration=duration
        )

    def pinch_out(
        self,
        *,
        center: Point | None = None,
        radius: float | None = None,
        percent: float = 80,
        duration: float = 0.5,
    ) -> None:
        """两指从中心附近展开至 radius；与 pinch_in 使用相反轨迹。"""
        self._pinch(
            True, center=center, radius=radius, percent=percent, duration=duration
        )

    def _slide_once(self, *, start, end, steps: int = 10):
        """按起止坐标执行一次底层滑动。"""
        self.device.swipe(start[0], start[1], end[0], end[1], steps=steps)

    def drag(self, start, end, duration: float):
        """拖动"""
        if not (
            isinstance(start, (list, tuple))
            and isinstance(end, (list, tuple))
            and len(start) == 2
            and len(end) == 2
        ):
            raise InvalidArgumentError(f"invalid drag coordinates: {start}->{end}")

        self.device.drag(start[0], start[1], end[0], end[1], duration)

    def slide(
        self,
        *,
        start=None,
        end=None,
        direction=None,
        steps: int = 10,
        times: int = 1,
        interval: float = 1.0,
    ):
        """解析滑动参数并按指定次数执行手势。"""

        if times <= 0:
            raise InvalidArgumentError("slide times must be greater than 0")

        if direction is not None:
            width, height = self.connection.refresh_screen_size()
            x_mid = int(width / 2)
            y_mid = int(height / 2)

            if direction == Direction.LEFT:
                start = (int(width * 0.85), y_mid)
                end = (int(width * 0.15), y_mid)
            elif direction == Direction.RIGHT:
                start = (int(width * 0.15), y_mid)
                end = (int(width * 0.85), y_mid)
            elif direction == Direction.UP:
                start = (x_mid, int(height * 0.65))
                end = (x_mid, int(height * 0.3))
            elif direction == Direction.DOWN:
                start = (x_mid, int(height * 0.4))
                end = (x_mid, int(height * 0.8))
            elif direction == Direction.DOWN_SLIGHT:
                start = (x_mid, int(height * 0.4))
                end = (x_mid, int(height * 0.5))
            else:
                raise InvalidArgumentError(f"invalid slide direction: {direction}")

        if not (
            isinstance(start, (list, tuple))
            and isinstance(end, (list, tuple))
            and len(start) == 2
            and len(end) == 2
        ):
            raise InvalidArgumentError(f"invalid slide coordinates: {start} -> {end}")

        if not all(isinstance(v, (int, float)) for v in (*start, *end)):
            raise InvalidArgumentError(f"invalid slide coordinates: {start} -> {end}")

        self.logger.debug("滑动 %s -> %s，次数=%s，步数=%s", start, end, times, steps)
        for i in range(times):
            try:
                self._slide_once(start=start, end=end, steps=steps)
            except Exception as exc:
                exc.add_note(f"滑动失败，第 {i+1}/{times} 次，{start} -> {end}")
                raise
            if i < times - 1:
                time.sleep(interval)
