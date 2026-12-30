# 动态模型使用指南

在工程根目录执行下面的命令。**正式测试用 runner，单条调试用 pytest，已有数据可以离线重解析和出报告。**

## 准备环境和用例

首次使用先执行 `uv sync`。连接手机、开启 USB 调试并授权，执行 `adb devices`，确认要用的手机状态为 `device`。环境问题见[安装说明](../../../../README.md#准备环境)。

在项目根目录的 `project.yaml` 填入手机序列号、任务名和测试套。示例运行 CLO 一轮。运行 PNM 时将 `case_dir` 改为 `tests/dynamic_pnm`。已有配置时修改对应字段，避免重复写相同的 YAML 键。

```yaml
execution:
  name: dynamic-clo-001
  output_dir: outputs
  rounds: 1
testbeds:
  lab_a:
    devices:
      - name: main
        serial: "YOUR_SERIAL"
        driver: adb
test_models:
  dynamic_model:
    runner:
      case_dir: tests/dynamic_clo
```

多台手机并行跑同一套用例时，在 `testbeds` 下增加 `lab_b` 等测试床，每床填写自己的 `main`。**每个测试床都跑完整测试套**，一轮跑完全部用例。不同测试床不能共用同一台手机。

## 正式运行

```powershell
uv run python -m exfw.models.dynamic.runner
```

使用其他配置文件时加 `--project-config lab.yaml`。结果写到 `outputs/dynamic-clo-001/`。再次运行前换一个任务名，已有任务目录不会被覆盖。

下列开关位于 `test_models.dynamic_model` 下，按需设置。

| 配置项 | 默认值 | 用途 |
| --- | --- | --- |
| `capture.enabled` | `true` | 关闭后不采集性能日志和 Trace，同时跳过解析。 |
| `analysis.enabled` | `true` | 关闭时保留已采集的文件，可以事后离线解析。 |
| `runner.generate_report` | `true` | 测试结束后自动生成性能 Excel。 |
| `steps.screenshot` | `true` | 控制普通步骤截图，和性能采集分开设置。 |
| `upload.enabled` | `false` | 本地出报告无需上传。需要时见[上传说明](upload/README.md)。 |

## 本地调试

```powershell
# 只列出用例，不操作手机
uv run python -m pytest tests/dynamic_clo --collect-only -q

# 调试一条用例，只跑流程，首次失败后停止
uv run python -m pytest tests/dynamic_clo/test_01_desk_setting.py::TestDeskSetting::test_desk_setting --testbed lab_a -p exfw.debug.plugin --log-cli-level=INFO
```

调试默认一轮，可加 `--exfw-rounds 3`。调试时关闭性能采集、解析和上传，保留动作统计和失败现场，结果在 `outputs/debug_runs/` 下。要检查实际采集，去掉 `-p exfw.debug.plugin`，按 YAML 开关和轮数运行。直接运行 pytest 时只选一个测试床。

需要编写或修改脚本时，参阅[用例指南](GUIDE.md)和 [Trace 命名与动作等待](trace.md)。

## 查看结果和生成报告

打开 runner 打印的任务目录。**`completed` 表示任务正常结束，用例通过率另看 HTML。** 某条用例失败后，已成功采集的数据仍可解析和出表。

| 要看什么 | 打开什么 |
| --- | --- |
| 哪条用例失败、哪轮采集或解析异常 | `execution_report.html`，在设备概览查看轮次日志，在用例列表展开详情 |
| 性能指标、各场景明细 | `performance_report.xlsx`，第 0 页为汇总。缺测值显示为 `-`，实测零值保留为 0 |
| 失败现场、原始数据 | `<测试床>/round_001/<用例>/` 下的 `pictures/`、`logs/` 和 `traces/`。轮次日志在 `round_001/logs/` |
| 没有自动生成 Excel | 先查 `runner.log`、采集和解析开关，再检查各测试床下的 `parsed_results.json` |
| 卡顿对应的候选 Trace | `<测试床>/bd_jank/` |

**只想重新出表**，直接使用已保存的解析结果。下面的 `$task` 指向整个任务目录，不要指向单个测试床。

```powershell
$task = "outputs/dynamic-clo-001"
uv run python -m exfw.models.dynamic.report --task-dir $task --output "$task/report.xlsx"
```

可加 `--round 1` 或 `--serial 手机序列号` 筛选。按默认解析文件出表会按所选范围重建对应床的 `bd_jank/`。需要重建执行报告时运行 `uv run python -m exfw.models.dynamic.result.execution_html --task-dir $task`。

## 重新解析历史任务

**解析算法或指标配置有变化**，或者测试时只采集了文件，可以用原始日志和 Trace 重算。无需连接手机。保留原任务的目录结构，给新解析文件和 Excel 分别取名。

```powershell
$task = "outputs/dynamic-clo-001"
uv run python -m exfw.models.dynamic.tools.reparse_case_results --task-dir $task --output-name parsed_results_v2.json
```

检查终端打印的各床文件路径和解析异常项数。每个测试床目录会多出一份 `parsed_results_v2.json`。再单独用这份文件生成对照报告。

```powershell
uv run python -m exfw.models.dynamic.report --task-dir $task --parsed-filename parsed_results_v2.json --output "$task/report_v2.xlsx"
```

对照报告保留原有卡顿归档。原始解析文件仍可使用，省略 `--parsed-filename` 即读取 `parsed_results.json`。更多说明见[离线重解析](tools/README.md)。

## 配置校验与迁移

- 任务目录已存在时更换 `execution.name`。轮数用正整数，省略 `execution.rounds` 默认为一轮。
- 旧版的 `execution.remote_output_dir` 移到 `test_models.dynamic_model.upload.remote_output_dir`。本地输出目录仍由 `execution.output_dir` 指定。
- 旧版 `steps` 下的 `picture_dir` 和 `filename_max_length` 已移除。新步骤截图存为 `pictures/*.jpg`。
