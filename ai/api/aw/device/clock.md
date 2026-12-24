# 系统时间与自动校时

通过 `self.device` 读写手机日期与时间。获取 Unix 时间戳或单调时间见[设备时间](system.md#屏幕状态与前台信息)。

## 读取时间

### `get_datetime` · 读取设备时间

`self.device.get_datetime() -> datetime`  [AdbDriver.get_datetime](../../../../src/exfw/aw/device/android/driver.py#L366)

返回带时区的 UTC 时间，例如 `now = self.device.get_datetime()`。

### `get_datetime` · 指定超时读取时间

`self.device.clock.get_datetime(*, timeout: float=10) -> datetime`  [ClockCapability.get_datetime](../../../../src/exfw/aw/device/android/capabilities/clock.py#L18)

仅在需调整查询超时时使用时钟子对象，例如 `self.device.clock.get_datetime(timeout=5)`。单位秒，同样返回 UTC 时间。

## 自动校时

### `get_auto_time` · 查询自动校时状态

`self.device.get_auto_time() -> bool`  [AdbDriver.get_auto_time](../../../../src/exfw/aw/device/android/driver.py#L381)

返回 `True` 表示已开启网络自动校时。

### `set_auto_time` · 切换自动校时

`self.device.set_auto_time(enabled: bool) -> None`  [AdbDriver.set_auto_time](../../../../src/exfw/aw/device/android/driver.py#L384)

传 `True` 开启，`False` 关闭。重新开启后实际同步可能有延迟。

## 手动设置时间

### `set_datetime` · 设置设备日期和时间

`self.device.set_datetime(value: datetime, *, backend: str='detector', timeout: float=10, tolerance: float=2) -> None`  [AdbDriver.set_datetime](../../../../src/exfw/aw/device/android/driver.py#L369)

`value` 必须是带时区的 `datetime`，不会改变手机时区。`timeout` 为单条命令超时，`tolerance` 为允许的读回误差，均以秒计。默认 `detector` 使用 Android 手动校时建议。`shell` 使用 date 命令，需要设备权限，失败不会自动切换后端。

成功后自动校时保持关闭。下面示例假定设备原先启用了自动校时，结束后恢复该开关。实际时间重新同步可能有延迟。原先为手动模式的设备需另行保存原时间并考虑运行耗时。

```python
from datetime import datetime, timezone

device = self.device
assert device.get_auto_time(), "本例要求初始状态为自动校时"
try:
    device.set_datetime(datetime(2026, 1, 1, 12, tzinfo=timezone.utc), tolerance=2)
finally:
    device.set_auto_time(True)
```
