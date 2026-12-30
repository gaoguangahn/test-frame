# Log 解析

[日志匹配](../../log_analysis.py)优先用清单中的采集项名称精确匹配 [profile.yaml](../../profile.yaml) 的 `log` 键。未配置或列表为空就跳过。单文件调用和无采集名称的历史记录使用文件名匹配，支持 `.log`、`.txt` 和 `.bd`。目录入口只扫描第一层。

同一文件中的多个指标共享一个 `LogContext`，雷达 JSON 首次读取后复用。直接调用 [LogParser](log_parser.py) 可取得单项的 `AnalyseResult`。

```python
from exfw.models.dynamic.analyse.engine import LogParser

with LogParser("actionstats_51.txt", device_brand="Honor") as parser:
    result = parser.parse_animation_jank()
    if result.success:
        print(result.data)
```

要取得与运行时一致的文件结果，可一次传入多个指标。

```python
from exfw.models.dynamic.analyse.log_analysis import parse_log_file

row = parse_log_file("actionstats_51.txt", ["parse_animation_jank", "parse_fling_jank"])
```

结果包含 `log_file`、`log_name`、`metrics`、`success`、`data` 和 `error`。`log_name` 保存文件名，`stage` 沿用清单中的阶段。IOStat 的采样时间和雷达时长仍取自文件名。
至少一项成功时保留成功项，失败项的名称和原因汇总在 `error`。雷达无匹配事件时保留观测时间，损坏的 JSON 会标记失败。

IOMeasure 分别统计 FS、Block 和 SCSI，某层缺失时保留其他层的计数。IOStat 按同一设备最早与最晚的有效时间点计算差值，只有一个时间点时保留明细。ProcMemory 各数据源独立提取，缺少 vmstat 时仍保留内存快照和压力数据。

## 轮级日志

- [AdbLog](parsers/logcat/adb_log.py) 按文件提取进程清理、启动及 iAware 请求。同一进程每次启动取严格早于启动的最早一条未使用请求。冷、热启动计数包含所有允许的请求，包括未匹配到启动的请求。解析结果保存结构化事件和计数。报告按文件识别高频段，再汇总各文件的统计。
- [EventsLog](parsers/logcat/events_log.py) 默认关闭解析。将 [profile.yaml](../../profile.yaml) 中的 `events_log: []` 改为 `events_log: [parse_events_log]` 后，每条有效的 `wm_activity_launch_time` 记录保留时间、包名、组件名和毫秒耗时。耗时为 0 时保留，没有匹配记录时解析成功并返回空列表。

[报告](../../../report/metrics/log/events_log.py)按会话、主设备序列号、轮次查找事件发生时所在的用例和 Trace。`AppLaunch` 计入应用启动，`AppClick` 和 `KbdPopup` 计入窗口响应。场景优先使用 Trace 描述，缺失时取用例中最近已开始的步骤。无法分类的事件只出现在明细和分组中。日志指标独立于 Trace 指标。

Logcat 时间没有年份和时区。解析结果按闰年内的秒数保存月日和时分秒。报告根据执行窗口确定 EventsLog 的年份，重出历史报告需使用与设备日志一致的本地时区。
