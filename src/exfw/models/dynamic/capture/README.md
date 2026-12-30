# 动态模型采集模块

采集模块确认本次执行取得了哪些日志和 Trace，记录明确的采集失败及原因。[解析模块](../analyse/engine/README.md)按[指标映射](../analyse/profile.yaml)从可用产物中提取数据。未配置指标的文件仍可留作诊断。

## 执行时机

`test_models.dynamic_model.capture.enabled` 默认开启，省略 `execution.rounds` 时执行一轮。runner 为每个测试床启动独立进程，结果写入各自的床名目录。[pytest 运行时](../dynamic_pytest/runtime.py)将本床 `main` 的序列号绑定到 [AdbCommands](../../../aw/device/android/adb.py)，交给本会话的[采集服务](service.py)。所有轮次的日志、快照和对时都使用这一台设备。

首轮的[轮级任务](../dynamic_pytest/round/round_capture.py)在首例初始化 `devices` 前启动日志。[用例 fixture](../dynamic_pytest/fixtures/capture.py)沿用同一采集服务。业务用例的 `AdbDriver` 由 pytest 按需连接，跨轮复用，末轮停止采集后释放。

| 阶段 | [默认配置](profile.yaml)和执行顺序 |
| --- | --- |
| `round_start` | 清空 Logcat，启动 `jank_log`、`events_log`、`adb_log`，清空内核日志后启动 `dmesg_log` |
| `case_start` | 清理旧 Trace，采集 `io_stat`、`proc_memory`，重置 `radar`，最后重置 `io_measure` |
| 用例操作 | 用 `self.tracer.collect()` 指定 Trace 采集区间 |
| `case_end` | 采集 `io_measure`、`io_stat`、`radar`、`proc_memory`，拉取 Trace |
| `round_end` | 采集 `dumpsys_meminfo`，按启动的逆序停止持续日志 |

[CaptureProfile](profile.py) 在启动前校验四个阶段的配置。各列表可以为空，同阶段不能重复。持续日志按配置顺序启动。`radar` 需要同时配置用例开始和结束两个阶段。

关闭采集或加载 `-p exfw.debug.plugin` 时，跳过性能采集、[设备时间采样](../dynamic_pytest/fixtures/time_sync.py)和解析。`self.tracer.collect()` 仍执行块内动作并传播业务异常，返回路径为 `None`。手动 `start_trace()` 和 `stop_trace()` 也返回 `None`。普通运行仍按 `upload.enabled` 决定是否上传执行状态，调试插件停用上传。

## 日志

只要启用 `jank_log`、`events_log`、`adb_log` 中任意一项，每轮启动前就执行一次 `logcat -b all -c`。清理失败时，这一组已配置的日志记为失败并跳过，避免混入上一轮数据。`dmesg_log` 单独执行 `dmesg -c`，不受 Logcat 清理结果影响。

| 实现 | 判断依据 |
| --- | --- |
| [持续日志](logs/continuous.py) | 动态模型管理整轮日志的后台进程。区分命令提前退出和框架主动停止。正常采集期间可以没有目标事件。 |
| [快照](logs/snapshot.py) | ProcMemory 每次用一条 `cat` 读取 4 个节点，IOMeasure 一条读取 6 个节点。部分节点读取失败且 ADB Shell v2 能分开数据和错误时，保留有效输出并单独记下错误。没有有效输出或无法分离错误时，只记录错误。 |
| [性能雷达](logs/radar.py) | 用例开始时重置并记录起点。重置失败时跳过本次导出，避免沿用上一条用例的计数。 |

`case_end` 配置 `io_measure` 后，每例开始时在其他前置采集完成后重置计数，默认在用例收尾时首先读取。重置失败会记录错误，跳过本例的 IOMeasure 读取，下一例重新尝试。该区间包含设备上同时发生的后台 IO。`io_stat` 仍分别采集起止快照。

用例内存快照分别保存在 `logs/proc_memory_start.txt` 和 `logs/proc_memory_end.txt`。解析结果保留 `stage`，Excel「10.内存数据」按阶段显示。

## Trace

```python
from exfw.aw.device import Direction

self.step("向上滑动")
with self.tracer.collect(self.device.serial, name="AppSwipe1", description="向上滑动"):
    self.device.swipe(direction=Direction.UP, times=1)
```

[动态模型](trace.py)为 `AppLaunch1`、`AppExit1`、`AppSwipe1`、`AppClick1` 等操作名加上 `<用例名>_loop<轮次>_` 前缀，按用例整理文件和场景。用例继续传入 `self.device.serial`。动态模型的采集器只接受本床主设备的序列号，传入其他设备时会在发送命令前报错。每个会话共用一个 [AW TraceCollector](../../../aw/trace/collector.py)，负责 Perfetto 启停、状态恢复、拉取和清理。

- 异常从 `with` 块内传出时，默认的 `delete_on_error=True` 仅丢弃当前块的 Trace，原异常继续传递。之前正常结束的 Trace 保留。块外断言失败也不会回删文件。`self.step()` 只记录业务步骤。
- 启动失败、停止失败、强制停止、拉取失败以及预期保留的文件缺失或为空，均按采集异常处理。无法确认进程是否退出时，跳过拉取和清理，用例收尾或下次准备时再恢复。
- 其他正常保留的文件均进入可用清单。采集阶段不预解析文件，也不按时长筛选。默认配置下的滑动 Trace 仍可用于卡顿归档。

## 采集清单与交接

每个测试床只写自己的 `session_result.json`。查整轮日志看 `rounds[].extensions.dynamic_model.capture`，查用例看 `rounds[].cases[].extensions.dynamic_model.capture`。两处使用同一结构，文件路径相对于该测试床目录。

| 字段 | 内容 |
| --- | --- |
| `logs` | 已保存的日志。每项含采集项名称 `name`、阶段 `stage` 和文件 `path`。起止快照各占一项 |
| `traces` | 可用的 Trace 文件，含文件名、路径、场景描述、时间范围与对时信息 |
| `errors` | 具体异常，含 `name`、`stage`、`error`，单个 Trace 的错误还带文件名 `trace` |
| `trace_intervals` | 存在未交付的 Trace 时才附加。保留原有报告时间线所需的信息，不提供文件路径，不参与解析或归档 |

一个采集项可以既有文件又有错误。例如 ProcMemory 有一个节点读取失败，其余节点的有效输出照常写入文件，`logs` 记录文件路径，`errors` 记录失败原因。业务动作失败后按策略丢弃当前 Trace，本身不算采集异常。用例结果和动作统计独立保存。

[结果处理器](../result/processor.py)先保存清单、动作统计和失败现场，再由 fixture 确认释放本次 AW 记录，随后提交解析。pytest 的 teardown 确定用例最终结果。清单保存失败时跳过确认和解析，保存错误以 `stage=save` 随后续会话写入保留。

[解析服务](../analyse/service.py)按日志清单中的 `name` 选择[解析方法](../analyse/profile.yaml)，按 `path` 打开文件，并将 `stage` 写入解析结果。比如 `radar` 对应 `actionstats_*.txt`，`io_stat` 和 `proc_memory` 的两次快照分别标记为 `start`、`end`。Trace 仍按文件名中的场景关键字匹配。清单中空列表表示没有文件，离线重解析和卡顿归档仅在历史结果缺少对应清单时查找目录。

已采集的 EventsLog 默认只留档。在解析配置中设置 `events_log: [parse_events_log]` 即可让新解析结果进入报告。Dmesg 和 AppSwipe 等未映射的文件仍可用于诊断。

```text
<任务目录>/<测试床名>/
├── session_result.json          # 每轮和每例的执行结果及采集记录
├── parsed_results.json          # 启用解析后保存的明细
└── round_001/
    ├── logs/                    # 整轮日志
    └── <用例目录>/
        ├── logs/                # 用例快照
        └── traces/
            └── <用例>_loop1_AppSwipe1.pftrace
```

是否启用采集看会话级 `extensions.dynamic_model.capture_enabled`。`extensions.dynamic_model.processing.capture_errors` 汇总轮次和用例的异常条数，详情可在 `execution_report.html` 中按轮次或用例查看。需要核对设备命令时查 `execution.log`。

## 扩展采集项

在 `logs/` 对应实现中添加采集命令和产物命名，在 [profile.py](profile.py) 对应阶段声明允许的名称，按需更新 [profile.yaml](profile.yaml)。有独立启停要求时，在 [service.py](service.py) 安排调用顺序。需要自动计算指标时，再配置[解析映射](../analyse/profile.yaml)。
