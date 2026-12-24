# 显示设置

通用、显示和动态用例均通过 `self.device` 使用 [AW 显示能力](../../../../src/exfw/aw/device/android/capabilities/display.py)。需要确认显示算法实际生效时，显示模型另有[日志等待](../../models/display/logs.md)。

## 亮度与自动亮度

### `get_brightness` · 读取亮度档位

`self.device.get_brightness() -> int`  [AdbDriver.get_brightness](../../../../src/exfw/aw/device/android/driver.py#L340)

返回系统整数档位，不直接表示屏幕亮度百分比或实际背光。

### `set_brightness` · 写入亮度档位

`self.device.set_brightness(value: int) -> None`  [AdbDriver.set_brightness](../../../../src/exfw/aw/device/android/driver.py#L343)

`value` 必须是整数，默认允许范围为 0–255，上限由设备 profile 的 `brightness_max` 决定。该操作不会切换自动亮度。

### `get_auto_brightness` · 读取自动亮度状态

`self.device.get_auto_brightness() -> bool`  [AdbDriver.get_auto_brightness](../../../../src/exfw/aw/device/android/driver.py#L346)

返回 `True` 表示已开启自动亮度。

### `set_auto_brightness` · 切换自动亮度

`self.device.set_auto_brightness(enabled: bool) -> None`  [AdbDriver.set_auto_brightness](../../../../src/exfw/aw/device/android/driver.py#L349)

传 `True` 开启，`False` 关闭。

**示例**　临时固定亮度后先恢复档位，再恢复自动模式。假定设备支持档位 128。

```python
device = self.device
original = device.get_brightness()
auto = device.get_auto_brightness()
try:
    device.set_auto_brightness(False)
    device.set_brightness(128)
    assert device.get_brightness() == 128
finally:
    try:
        device.set_brightness(original)
    finally:
        device.set_auto_brightness(auto)
```

## 方向与自动旋转

### `get_orientation` · 查询屏幕方向

`self.device.get_orientation() -> Orientation`  [AdbDriver.get_orientation](../../../../src/exfw/aw/device/android/driver.py#L352)

返回默认屏幕相对自然方向的 `Orientation` 枚举值。

### `set_orientation` · 锁定屏幕方向

`self.device.set_orientation(orientation: Orientation | str, *, timeout: float=10) -> None`  [AdbDriver.set_orientation](../../../../src/exfw/aw/device/android/driver.py#L355)

从 `exfw.aw.device` 导入 `Orientation`。支持 `NATURAL`、`LEFT`、`UPSIDE_DOWN`、`RIGHT`。例如 `self.device.set_orientation(Orientation.LEFT)`，`timeout` 为等待生效的正秒数。

### `get_auto_rotation` · 读取自动旋转状态

`self.device.get_auto_rotation() -> bool`  [AdbDriver.get_auto_rotation](../../../../src/exfw/aw/device/android/driver.py#L360)

返回 `True` 表示允许自动旋转。

### `set_auto_rotation` · 切换自动旋转

`self.device.set_auto_rotation(enabled: bool) -> None`  [AdbDriver.set_auto_rotation](../../../../src/exfw/aw/device/android/driver.py#L363)

`True` 解除锁定，`False` 锁定当前实际方向。临时修改前保存方向和旋转模式，结束时恢复。软件旋转不能替代实际旋转或折叠设备。
