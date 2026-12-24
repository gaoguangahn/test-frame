# 动态模型的 Trace、步骤与截图

普通动态用例通过 `DynamicCase` 注入的主机和 `self.tracer` 采集。动作范围、编号和等待见[动态 Trace 规则](../../../coding/models/dynamic/trace.md)。

## 采集与步骤

### `collect` · 采集单次动作

`self.tracer.collect`  [DynamicTraceCollector.collect](../../../../src/exfw/models/dynamic/capture/trace.py#L46)

参数同 [AW Perfetto](../../aw/trace.md#perfetto)。传主机序列号和短名称，框架自动添加用例名与执行轮次。业务循环中每轮使用不同短名。

```python
import time

self.step("打开百度")
with self.tracer.collect(self.device.serial, "AppLaunch1", description="启动百度"):
    self.device.start_app("百度")
    time.sleep(3)
```

### `start_trace` · 手动开启采集

`self.tracer.start_trace`  [DynamicTraceCollector.start_trace](../../../../src/exfw/models/dynamic/capture/trace.py#L64)

例如 `self.tracer.start_trace(self.device.serial, "AppLaunch1")`。沿用模型命名，检查返回路径并在 `finally` 中调用 `self.tracer.stop_trace(self.device.serial)`。

### `build_trace_name` · 预览最终

`self.tracer.build_trace_name(name: str | None) -> str | None`  [DynamicTraceCollector.build_trace_name](../../../../src/exfw/models/dynamic/capture/trace.py#L29)

Trace 名称 传短名得到带前缀的名称，传 `None` 保留默认命名。采集时直接传短名即可。

## 步骤记录与截图

### `step` · 记录业务步骤

`self.step(description: str, *, screenshot: bool | None=None, **extra: Any) -> dict[str, Any]`  [DynamicCase.step](../../../../src/exfw/models/dynamic/base_case.py#L125)

`step` 返回步骤字典。`description` 写业务目的，`screenshot` 省略时遵循配置。可用 `self.step("打开详情", screenshot=True, item_index=2)` 附加字段。

### `capture_screenshot` · 主动保存步骤截图

`self.capture_screenshot(*, description: str, step_index: int) -> str | None`  [DynamicCase.capture_screenshot](../../../../src/exfw/models/dynamic/base_case.py#L160)

传步骤说明和序号，返回相对用例产物目录的路径，截图失败时返回 `None`。

### `capture_failure_screenshot` · 保存失败现场

`self.capture_failure_screenshot() -> str | None`  [DynamicCase.capture_failure_screenshot](../../../../src/exfw/models/dynamic/base_case.py#L152)

截取当前主机界面，返回相对路径或 `None`。通常由框架失败钩子调用。

## 独立回放基类

### `recovery_step` · 执行回放恢复动作

`self.recovery_step(attempt: int)`  [DynamicReplayCase.recovery_step](../../../../src/exfw/models/dynamic/replay_case.py#L28)

仅 `DynamicReplayCase` 的恢复回调。默认收到尝试序号后在 `replay_device` 上返回一次，普通 `DynamicCase` 不提供此方法。
