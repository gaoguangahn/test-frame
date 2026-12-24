# 性能采集

Perfetto 采集系统 Trace，Simpleperf 采集指定进程的性能数据。下文 `serial` 为设备序列号。动态用例使用[模型自带的采集入口](../models/dynamic/capture.md)，避免绕过命名前缀。

## Perfetto

### `collect` · 在操作期间采集

`tracer.collect(serial: str, name: str | None=None, *, description: str='', delete_on_error: bool=True) -> Generator[str, None, None]`  [TraceCollector.collect](../../../src/exfw/aw/trace/collector.py#L395)

Trace @9-18

### `start_trace` · 手动启动跟踪

`tracer.start_trace(serial: str, name: str | None=None, *, description: str='') -> str | None`  [TraceCollector.start_trace](../../../src/exfw/aw/trace/collector.py#L94)

以设备序列号启动，`name` 为可选短名，`description` 为动作说明。返回设备端路径或 `None`。同一设备不能重复启动。

### `stop_trace` · 手动停止跟踪

`tracer.stop_trace(serial: str) -> str | None`  [TraceCollector.stop_trace](../../../src/exfw/aw/trace/collector.py#L168)

在 `finally` 中按序列号停止，成功时返回路径。若停止失败，先检查活动状态。

### `is_trace_active` · 查询跟踪状态

`tracer.is_trace_active(serial: str) -> bool`  [TraceCollector.is_trace_active](../../../src/exfw/aw/trace/collector.py#L233)

返回框架是否仍管理该设备的活动采集。

### `get_active_trace_path` · 获取当前跟踪文件路径

`tracer.get_active_trace_path(serial: str) -> str | None`  [TraceCollector.get_active_trace_path](../../../src/exfw/aw/trace/collector.py#L239)

返回设备端路径，无活动采集时为 `None`。

### `get_active_trace_pid` · 获取当前采集进程号

`tracer.get_active_trace_pid(serial: str) -> int | None`  [TraceCollector.get_active_trace_pid](../../../src/exfw/aw/trace/collector.py#L246)

返回 Perfetto 的 PID，无活动采集时为 `None`。

### `stop_all` · 停止全部跟踪

`tracer.stop_all() -> None`  [TraceCollector.stop_all](../../../src/exfw/aw/trace/collector.py#L253)

影响所有托管设备。仅结束当前设备时用 `stop_trace(serial)`。

### `pull_trace_directory` · 拉取跟踪目录

`tracer.pull_trace_directory(serial: str, local_dir: str | Path) -> Path | None`  [TraceCollector.pull_trace_directory](../../../src/exfw/aw/trace/collector.py#L264)

将设备端 Trace 目录复制到电脑 `local_dir`，返回本地路径或 `None`。不会自动停止采集。

### `delete_trace` · 删除单个跟踪文件

`tracer.delete_trace(serial: str, trace_path: str) -> bool`  [TraceCollector.delete_trace](../../../src/exfw/aw/trace/collector.py#L355)

传设备端路径 `trace_path`，返回是否成功。先确认产物已保存。

### `clean_device_traces` · 清理设备跟踪目录

`tracer.clean_device_traces(serial: str) -> bool`  [TraceCollector.clean_device_traces](../../../src/exfw/aw/trace/collector.py#L314)

删除指定设备采集目录中的 .pftrace 文件，返回是否成功。确保目录内没有仍在写入或待保存的文件。

### `completed_trace_records` · 读取已完成记录

`tracer.completed_trace_records(serial: str) -> tuple[TraceRecord, ...]`  [TraceCollector.completed_trace_records](../../../src/exfw/aw/trace/collector.py#L377)

返回指定设备已完成采集记录的元组快照，供保存采集信息使用。

### `acknowledge_trace_records` · 确认记录已保存

`tracer.acknowledge_trace_records(serial: str, records: tuple[TraceRecord, ...]) -> None`  [TraceCollector.acknowledge_trace_records](../../../src/exfw/aw/trace/collector.py#L382)

传持久化成功的原快照，只移除对应记录，保留之后新完成的记录。

## Simpleperf

从 `exfw.aw.trace` 导入 `SimpleperfCollector`，示例中的 `perf` 是其实例。

### `get_pid_list` · 查询目标进程号

`perf.get_pid_list(serial: str, process_names: Sequence[str]) -> list[int]`  [SimpleperfCollector.get_pid_list](../../../src/exfw/aw/trace/simpleperf.py#L340)

传设备序列号和进程名列表，返回 PID 列表。空列表时先确认进程已启动。

### `start` · 启动持续采样

`perf.start(serial: str, pid_list: Sequence[int]) -> str | None`  [SimpleperfCollector.start](../../../src/exfw/aw/trace/simpleperf.py#L79)

传非空 PID 列表，成功时返回设备端输出路径。检查启动结果后再触发待测动作。

### `stop` · 停止持续采样

`perf.stop(serial: str) -> str | None`  [SimpleperfCollector.stop](../../../src/exfw/aw/trace/simpleperf.py#L141)

停止指定设备上的活动采样，返回设备端路径或 `None`。持续采样要在 `finally` 中收尾。

```python
from exfw.aw.trace import SimpleperfCollector

perf = SimpleperfCollector()
serial = self.device.serial
pids = perf.get_pid_list(serial, [package_name])
assert pids, "目标进程尚未启动"
path = perf.start(serial, pids)
assert path, "Simpleperf 启动失败"
try:
    self.device.click(text="详情")
finally:
    perf.stop(serial)
```

### `record` · 启动定时采样

`perf.record(serial: str, pid_list: Sequence[int], duration_s: int) -> str | None`  [SimpleperfCollector.record](../../../src/exfw/aw/trace/simpleperf.py#L185)

`duration_s` 为采样秒数。异步返回输出路径或 `None`。例如 `perf.record(serial, pids, duration_s=10)`，采样结束后再读取产物。

### `is_active` · 查询采样状态

`perf.is_active(serial: str) -> bool`  [SimpleperfCollector.is_active](../../../src/exfw/aw/trace/simpleperf.py#L301)

返回指定设备是否仍有托管采样。

### `get_active_path` · 查询采样文件路径

`perf.get_active_path(serial: str) -> str | None`  [SimpleperfCollector.get_active_path](../../../src/exfw/aw/trace/simpleperf.py#L319)

返回当前设备端输出路径，无活动采样时为 `None`。

### `stop_all` · 停止全部采样

`perf.stop_all() -> None`  [SimpleperfCollector.stop_all](../../../src/exfw/aw/trace/simpleperf.py#L329)

停止框架管理的所有设备上的 Simpleperf 采样。
