# 显示模型的日志采集与等待

使用 `self.display_logs` 采集主设备日志，默认文件为用例产物目录下的 `display/display_logcat.log`。模型已创建对象，无需另起采集进程。

## 日志采集和等待

### `recording` · 在代码块内采集日志

`self.display_logs.recording()`  [DisplayLogs.recording](../../../../src/exfw/models/display/capture/logcat.py#L64)

用 `with self.display_logs.recording():` 管理采集的启动与停止，触发动作和等待日志放在块内。

### `mark` · 标记观察起点

`self.display_logs.mark() -> int`  [DisplayLogs.mark](../../../../src/exfw/models/display/capture/logcat.py#L71)

返回当前日志末尾的字节偏移。操作前取 `mark = logs.mark()`，将其传给等待方法的 `since`。省略时，等待从调用当时的末尾开始，可能漏掉刚刚产生的结果。

### `read_samples` · 读取已采集样本

`self.display_logs.read_samples(*, since: int=0) -> list[DisplaySample]`  [DisplayLogs.read_samples](../../../../src/exfw/models/display/capture/logcat.py#L101)

从 `since` 偏移起解析完整行，默认从文件开头读取。返回样本列表，采集停止后仍可使用。

三种等待均返回 `DisplaySample`，读取 `kind`、`value` 和 `raw`。`timeout` 单位秒，超时抛出 `OperationError`。

### `wait_brightness` · 等待亮度稳定

`self.display_logs.wait_brightness(expected: float | None=None, *, tolerance: float=15, stable_for: float=2, stability_tolerance: float=1, timeout: float=15, since: int | None=None) -> DisplaySample`  [DisplayLogs.wait_brightness](../../../../src/exfw/models/display/capture/logcat.py#L111)

`expected` 为空时只等稳定。有目标值时同时检查 `tolerance`。至少收到一个新样本后，`stable_for` 秒内的变化不能超过 `stability_tolerance`。样本取自 `setDisplayBrightness` 日志第二个字段，保留原始单位，不直接等同于系统档位或 nit。

示例假定自动亮度已关闭且已登记恢复，`target` 为系统档位，`800` 为示例设备的预期日志值。

```python
logs = self.display_logs
with logs.recording():
    mark = logs.mark()
    self.device.set_brightness(target)
    sample = logs.wait_brightness(expected=800, tolerance=15, timeout=20, since=mark)
    self.step("亮度达到目标", brightness=sample.value)
```

### `wait_ambient_lux` · 等待环境光达到目标

`self.display_logs.wait_ambient_lux(expected: float, *, tolerance: float=1, timeout: float=15, since: int | None=None) -> DisplaySample`  [DisplayLogs.wait_ambient_lux](../../../../src/exfw/models/display/capture/logcat.py#L165)

`expected` 和 `tolerance` 分别为目标照度和允许误差，单位 lx。匹配算法日志的 `mAmbientLux`，见[环境光注入示例](environment.md)。

### `wait_mode` · 等待显示模式切换

`self.display_logs.wait_mode(mode: str, *, timeout: float=15, since: int | None=None) -> DisplaySample`  [DisplayLogs.wait_mode](../../../../src/exfw/models/display/capture/logcat.py#L177)

`mode` 为日志中的模式名，例如 `logs.wait_mode("MODE_IMAGE", since=mark)`。

## 手动控制与离线解析

### `start` · 手动开启日志采集

`self.display_logs.start(serial: str | None=None, context: dict | None=None) -> None`  [DisplayLogs.start](../../../../src/exfw/models/display/capture/logcat.py#L36)

跨代码段采集时使用，默认绑定主设备。需要自行安排停止。

### `stop` · 手动停止日志采集

`self.display_logs.stop(serial: str | None=None, context: dict | None=None) -> str | None`  [DisplayLogs.stop](../../../../src/exfw/models/display/capture/logcat.py#L50)

在 `finally` 中调用，返回日志文件路径或 `None`。

### `parse_display_line` · 离线解析单行显示日志

从 [exfw.models.display.analyse.logs](../../../../src/exfw/models/display/analyse/logs.py#L22) 导入 `parse_display_line(line: str) -> list[DisplaySample]`，逐行解析已有日志文件。
