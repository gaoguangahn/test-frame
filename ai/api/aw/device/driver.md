# 设备驱动与连接

框架已注入 `self.device`。用例沿用会话连接，无需自行连接、重置或关闭。

## 设备属性

### `serial` · 设备序列号

`self.device.serial`  [AdbDriver.serial](../../../../src/exfw/aw/device/android/driver.py#L84)

用于指定采集设备或区分多台手机。

### `model` · 设备型号

`self.device.model`  [AdbDriver.model](../../../../src/exfw/aw/device/android/driver.py#L88)

读取当前驱动的型号信息。

### `width` · 屏幕宽度

`self.device.width`  [AdbDriver.width](../../../../src/exfw/aw/device/android/driver.py#L92)

获取宽度像素值，旋转后需成对读取宽高时调用 `get_screen_size()`。

### `height` · 屏幕高度

`self.device.height`  [AdbDriver.height](../../../../src/exfw/aw/device/android/driver.py#L96)

获取高度像素值。

### `logger` · 驱动日志器

`self.device.logger`  [AdbDriver.logger](../../../../src/exfw/aw/device/android/driver.py#L100)

访问当前设备绑定的日志对象。

### `device` · 底层

`self.device.device`  [AdbDriver.device](../../../../src/exfw/aw/device/android/driver.py#L104)

UIAutomator 对象 仅在接口明确要求时传 `self.device.device`，如 `PopupDetector.detect_watcher`。

## 基础命令

### `shell_cmd` · 执行手机端命令

`self.device.shell_cmd(cmd: str, timeout: int=10) -> str`  [AdbDriver.shell_cmd](../../../../src/exfw/aw/device/android/driver.py#L107)

返回命令输出，`timeout` 单位秒。例如 `self.device.shell_cmd("getprop ro.product.model")`。

### `adb_cmd` · 执行主机端

`self.device.adb_cmd(cmd: str, timeout: int=10) -> str`  [AdbDriver.adb_cmd](../../../../src/exfw/aw/device/android/driver.py#L110)

ADB 命令 传当前设备的 adb 子命令，返回输出文本。`timeout` 单位秒。已有专用接口时优先使用专用接口。

## 独立工具的连接管理

### `connect` · 建立设备连接

`AdbDriver.connect(serial: str, model: str | None=None, logger: Logger | None=None, *, profile: AndroidProfile | None=None) -> AdbDriver`  [AdbDriver.connect](../../../../src/exfw/aw/device/android/driver.py#L55)

独立工具按序列号连接，`profile` 可指定厂商配置。使用上下文自动释放，详见[连接机制](../../../../src/exfw/aw/device/README.md)。

```python
from exfw.aw.device import AdbDriver

with AdbDriver.connect(serial) as device:
    size = device.get_screen_size()
```

### `reconnect` · 重新连接设备

`device.reconnect() -> None`  [AdbDriver.reconnect](../../../../src/exfw/aw/device/android/driver.py#L65)

为当前设备重新建立连接。恢复后重新获取页面对象。

### `reset_uiautomator_service` · 重置自动化服务

`device.reset_uiautomator_service()`  [AdbDriver.reset_uiautomator_service](../../../../src/exfw/aw/device/android/driver.py#L445)

清理并重启 UIAutomator 服务，仅用于服务异常恢复。

### `close` · 关闭驱动

`device.close() -> None`  [AdbDriver.close](../../../../src/exfw/aw/device/android/driver.py#L68)

释放本实例持有的资源，由连接持有者调用。
