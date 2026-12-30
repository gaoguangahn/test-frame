# 离线重解析

只修改了 Excel 布局或统计公式时，直接[重新出表](../README.md#查看结果和生成报告)。修改了解析算法、开启了新的日志指标，或原任务只采集未解析时，按下面两步操作。

## 1. 重算整个任务

保留各测试床的 `session_result.json`、原始日志和 Trace。复制历史任务时一起复制任务清单和各床目录。命令在工程根目录执行，`--task-dir` 指向各测试床的父目录。

```powershell
$task = "outputs/dynamic-clo-001"
uv run python -m exfw.models.dynamic.tools.reparse_case_results --task-dir $task --output-name parsed_results_v2.json
```

- 处理全部测试床、全部轮次、轮次日志和用例数据。具体指标由当前[解析配置](../analyse/profile.yaml)决定。采集了 EventsLog 时，可把 `events_log: []` 改为 `events_log: [parse_events_log]` 后重算。
- `--output-name` 只填新 JSON 文件名。每床各生成一份，同名文件已存在时换个名称。原始会话、原解析结果和原报告保持不变。
- 终端显示每床的结果文件和异常项数。没有目标事件可以正常返回空结果。解析有异常时仍保留成功的明细，命令返回 1，具体原因见新文件中的 `error`。
- 旧版按用例导出的 `after_payload.json` 已取消。重新出表需要本次生成的整床解析文件。

## 2. 用新文件出对照报告

```powershell
uv run python -m exfw.models.dynamic.report --task-dir $task --parsed-filename parsed_results_v2.json --output "$task/report_v2.xlsx"
```

`--parsed-filename` 与上一步的 `--output-name` 保持一致。某个入选测试床的文件不存在、不可读或与原会话不匹配时，命令会报错。指定新文件时不更新 `bd_jank/`，执行 HTML 仍反映原测试时的状态。

## 在 Python 中调用

```python
from pathlib import Path

from exfw.models.dynamic.tools.reparse_case_results import reparse_task
from exfw.models.dynamic.report.report_generate import generate_performance_report

task = Path("outputs/dynamic-clo-001")
name = "parsed_results_v3.json"
errors = reparse_task(task, output_name=name)
if not errors:
    generate_performance_report(task, task / "report_v3.xlsx", parsed_filename=name)
```

另一个维护工具 [patch_trace_records.py](patch_trace_records.py) 用于修正历史 Trace 时间，可用 `--dry-run` 预览。正常重解析无需执行。
