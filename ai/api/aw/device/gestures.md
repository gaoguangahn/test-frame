# 滑动、拖动与多指手势

通过 `self.device` 操作。性能动态模型按[场景动作](../../models/dynamic/actions.md)选滑动入口。下方示例独立使用，像素值需按当前屏幕调整。

## 滑动与拖动

### `slide` · 按方向或起止点滑动

`self.device.slide(*, start=None, end=None, direction=None, steps: int=10, times: int=1, interval: float=1.0)`  [AdbDriver.slide](../../../../src/exfw/aw/device/android/driver.py#L249)

传 `direction` 或同时传 `start` 和 `end`，方向优先。`Direction` 表示手指方向，支持 `UP`、`DOWN`、`LEFT`、`RIGHT`、`DOWN_SLIGHT`。`steps` 是单次手势步数，`times` 是正整数次数，`interval` 为组内间隔秒数，末次后不额外等待。起止点可传像素或屏幕比例 `0 <= v < 1`。

```python
from exfw.aw.device import Direction

self.device.slide(direction=Direction.UP, times=3)
```

### `drag` · 拖动控件

`self.device.drag(start, end, duration: float)`  [AdbDriver.drag](../../../../src/exfw/aw/device/android/driver.py#L268)

从 `start` 拖到 `end`，两点可用像素或屏幕比例，`duration` 为持续秒数。例如 `self.device.drag(start=(0.2, 0.5), end=(0.6, 0.5), duration=0.4)`。

## 连续触摸和双指手势

以下接口都用当前屏幕的像素坐标，可从 `self.device.get_screen_size()` 获取宽高。

### `touch_path` · 单指连续触摸

`self.device.touch_path(segments: Sequence[TouchSegment], *, interval: float=0.01) -> None`  [AdbDriver.touch_path](../../../../src/exfw/aw/device/android/driver.py#L271)

`segments` 每段为 `(起点, 终点, 持续秒数)`。相邻段首尾相接，起终点相同表示停留。全程只按下一次，结束或失败时抬起。`interval` 是目标发送间隔，单位秒，实际时序受调度和 RPC 延迟影响。

```python
self.device.touch_path([
    ((200, 800), (200, 800), 0.8),
    ((200, 800), (200, 300), 0.5),
    ((200, 300), (200, 300), 1.0),
])
```

### `multi_touch` · 双指同步直线移动

`self.device.multi_touch(paths: Sequence[tuple[Point, Point]], *, duration: float=0.5) -> None`  [AdbDriver.multi_touch](../../../../src/exfw/aw/device/android/driver.py#L276)

`paths` 必须包含两组 `(起点, 终点)`，`duration` 为两指同步移动的秒数。

```python
self.device.multi_touch([
    ((200, 600), (400, 600)),
    ((800, 600), (600, 600)),
], duration=0.5)
```

缩放时 `center` 是中心点，`radius` 为外侧半径，可省略并按屏幕自动计算。`percent` 取值 (0, 100]，`duration` 单位秒。

### `pinch_in` · 双指收拢

`self.device.pinch_in(*, center: Point | None=None, radius: float | None=None, percent: float=80, duration: float=0.5) -> None`  [AdbDriver.pinch_in](../../../../src/exfw/aw/device/android/driver.py#L281)

两指从外侧向中心移动，常用于缩小图片。例如 `self.device.pinch_in(percent=80)`。

### `pinch_out` · 双指展开

`self.device.pinch_out(*, center: Point | None=None, radius: float | None=None, percent: float=80, duration: float=0.5) -> None`  [AdbDriver.pinch_out](../../../../src/exfw/aw/device/android/driver.py#L293)

两指由内向外移动，常用于放大图片。例如 `self.device.pinch_out(center=(500, 600), radius=200)`。
