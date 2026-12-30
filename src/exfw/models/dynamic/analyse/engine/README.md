# 动态模型内置解析引擎

引擎从 `metric-parser 2.0.8` 迁入，随 `exfw` 发布。指标算法、SQL、单位和数据结构在这里维护。
[日志](log/README.md)和 [Trace](trace/README.md) 各自管理文件上下文，统一返回 [AnalyseResult](result.py)。

## 从配置到结果

1. 正常执行和离线补解析共用 [profile.yaml](../profile.yaml)。启用解析时，[配置校验](../profile.py)检查公开方法名，用 Trace 方法签名检查未知参数和缺少的必填参数。校验不启动 Perfetto。
2. [AnalysisService](../service.py) 复用调用方的线程池，先处理日志，再处理 Trace。日志按文件提交，Trace 按文件和指标提交。单项失败不会丢弃其余结果。
3. [日志处理](../log_analysis.py)和 [Trace 处理](../trace_analysis.py)负责文件匹配、调用引擎和组装结果。服务排序并补回场景，调用方负责保存和上传。解析成功可以有零值或空明细，解析结果与用例是否通过分别记录。

## 解析结果约定

| 情况 | 引擎输出与报告处理 |
| --- | --- |
| 正常查询没有命中 | `success=True`，事件列表为空，快照可为空字典。雷达保留观测时间，没有卡顿时计 0 次 |
| 有可用数据但某个数值缺失 | 该值为 `None`，写入 JSON 为 `null`。报告按字段剔除缺失样本，Excel 用 `-` 显示，实测零值照常统计 |
| 辅助查询异常 | 记录原因，保留已有主指标。线程状态没有记录时返回 `{}`，存在记录且某种状态未发生时该状态耗时为 0 |
| 文件无法读取、必要查询或解析程序失败 | 本项 `success=False`，记录 `error`，其他文件和独立指标继续解析 |

单个日志的 `data` 以指标名为键。至少有一项成功就保留这些键，失败项名称和原因写入文件的 `error`。会话中的解析汇总仍可显示 `partial`，表示这批任务中有解析错误。正常的空结果或字段缺失不会单独产生这个状态。

## 新增指标

在对应的 `parsers/` 中实现分析器，从该目录的 `__init__.py` 导出。由 [LogParser](log/log_parser.py) 或 [TraceParser](trace/trace_parser.py) 的公开方法直接调用，方法名就是配置使用的指标名。需要自动解析时再加入映射，按需接入报告。

打包时保留 `log/configs/memory_metric.json`、`trace/configs/click_whitelist.yaml` 和 `trace/res/trace_processor_shell_win.exe`。

在工程根目录运行离线回归

```powershell
uv run python -m pytest -q tools/framework/test_dynamic_analysis_engine.py tools/framework/test_dynamic_profiles.py tools/framework/test_dynamic_trace_metrics.py tools/framework/test_dynamic_log_metrics.py tools/framework/test_log_report_missing.py tools/framework/test_report_render.py
```
