# 系统设置、设备状态与环境模拟

通过 `self.device` 获取状态。亮度、旋转见[显示设置](display.md)，系统日期和校时见[时钟](clock.md)。

## Android 设置项

- `namespace` 取 `system`、`secure` 或 `global`。`user` 默认当前用户，也可传非负整数用户 ID。

### `get` · 读取原始设置值

`self.device.settings.get(namespace: str, key: str, *, user: int | str='current') -> str | None`  [SettingsCapability.get](../../../../src/exfw/aw/device/android/capabilities/settings.py#L21)

返回字符串，设置不存在时返回 `None`。

### `get_int` · 读取整数设置值

`self.device.settings.get_int(namespace: str, key: str, *, user: int | str='current') -> int`  [SettingsCapability.get_int](../../../../src/exfw/aw/device/android/capabilities/settings.py#L26)

缺失或无法解析为整数时抛出异常。

```python
timeout_ms = self.device.settings.get_int("system", "screen_off_timeout")
```

### `get_bool` · 读取布尔设置值

`self.device.settings.get_bool(namespace: str, key: str, *, user: int | str='current') -> bool`  [SettingsCapability.get_bool](../../../../src/exfw/aw/device/android/capabilities/settings.py#L33)

将 0 或 1 解析为布尔值，缺失或无效时抛出异常。

### `put` · 写入系统设置

`self.device.settings.put(namespace: str, key: str, value: str | int | bool, *, user: int | str='current') -> None`  [SettingsCapability.put](../../../../src/exfw/aw/device/android/capabilities/settings.py#L39)

接受字符串、整数或布尔值，写入后读回确认。修改前保存原值，不能直接写回 `None`。

## 屏幕状态与前台信息

### `screen_state` · 查询亮灭屏状态

`self.device.screen_state() -> str | None`  [AdbDriver.screen_state](../../../../src/exfw/aw/device/android/driver.py#L421)

返回 `"AWAKE"`、`"SLEEP"` 或 `None`，未知状态不可当作已灭屏。

### `lock` · 灭屏

`self.device.lock()`  [AdbDriver.lock](../../../../src/exfw/aw/device/android/driver.py#L424)

先查询屏幕状态，必要时使屏幕休眠。

### `unlock` · 唤醒并尝试解锁

`self.device.unlock()`  [AdbDriver.unlock](../../../../src/exfw/aw/device/android/driver.py#L427)

仅能尝试解除普通锁屏，不能输入密码。

### `top_activity` · 读取前台页面

`self.device.top_activity() -> tuple[str | None, str | None]`  [AdbDriver.top_activity](../../../../src/exfw/aw/device/android/driver.py#L430)

`package, activity = self.device.top_activity()` 获取包名和完整 Activity 类名。解析失败可能返回 `(None, None)`，特殊系统窗口可能返回 `(None, 窗口名)`。

### `monotonic_time` · 读取单调时间

`self.device.monotonic_time() -> float`  [AdbDriver.monotonic_time](../../../../src/exfw/aw/device/android/driver.py#L433)

返回设备单调秒数，用于计算经过时长。失败可能返回 `0.0`。

### `absolute_time` · 读取绝对时间

`self.device.absolute_time() -> float`  [AdbDriver.absolute_time](../../../../src/exfw/aw/device/android/driver.py#L436)

返回设备 Unix 时间戳，单位秒。失败可能返回 `0.0`。

### `get_detail_info` · 查询设备详情

`self.device.get_detail_info() -> dict`  [AdbDriver.get_detail_info](../../../../src/exfw/aw/device/android/driver.py#L439)

返回包含型号、SDK 等信息的字典。

### `reboot_device` · 重启设备

`self.device.reboot_device(reboot_wait: int=300) -> u2.Device`  [AdbDriver.reboot_device](../../../../src/exfw/aw/device/android/driver.py#L442)

重启并重新连接，`reboot_wait` 单位秒。返回新的 UIAutomator 对象，旧页面对象需重新查询。

## 荣耀环境模拟

### `profile` · 读取厂商环境配置

`self.device.environment.profile -> HonorProfile`  [HonorEnvironmentCapability.profile](../../../../src/exfw/aw/device/android/capabilities/honor_environment.py#L15)

需要 `HonorProfile`，不支持的配置会抛出异常。

### `get_mock_ambient_lux` · 读取模拟照度

`self.device.environment.get_mock_ambient_lux() -> float`  [HonorEnvironmentCapability.get_mock_ambient_lux](../../../../src/exfw/aw/device/android/capabilities/honor_environment.py#L21)

返回单位为 lx 的模拟输入值，不能据此判断算法已生效。

### `set_mock_ambient_lux` · 写入模拟照度

`self.device.environment.set_mock_ambient_lux(lux: float) -> None`  [HonorEnvironmentCapability.set_mock_ambient_lux](../../../../src/exfw/aw/device/android/capabilities/honor_environment.py#L32)

`lux` 传非负有限数值，单位 lx。参考[注入与恢复示例](../../models/display/environment.md)。

### `push_thermal_test` · 部署温控模拟工具

`self.device.environment.push_thermal_test(local_path: str | Path | None=None) -> None`  [HonorEnvironmentCapability.push_thermal_test](../../../../src/exfw/aw/device/android/capabilities/honor_environment.py#L40)

省略 `local_path` 时推送内置程序，也可传电脑端工具路径。

### `set_mock_temperatures` · 注入温度值

`self.device.environment.set_mock_temperatures(values: Mapping[int, int]) -> None`  [HonorEnvironmentCapability.set_mock_temperatures](../../../../src/exfw/aw/device/android/capabilities/honor_environment.py#L49)

参数为非空映射，例如 `{29: 25000}`，键为非负整数传感器编号，值为原始整数。设备权限、单位和恢复方式见[温控示例](../../models/display/environment.md#温控模拟)。
