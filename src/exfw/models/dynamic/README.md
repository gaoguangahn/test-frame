# 动态模型使用指南

动态模型用于测试应用启动、退出、滑动和点击响应等性能场景。调试一条用例、一个文件或单个测试床时直接用 **pytest**。正式运行一批用例，或在多个测试床并行运行并生成汇总报告时用 **runner**。

## 准备环境和用例

在工程根目录执行 `uv sync`。连接手机、开启 USB 调试并授权，用 `adb devices` 确认手机状态为 `device`。uv 安装和依赖下载排查见 [框架环境配置](../../../../README.md#准备环境)。

在 `project.yaml` 中为每个动态模型测试床设置一个名为 `main` 的主设备。下面以单个测试床为例，将 `YOUR_SERIAL` 换成实际设备序列号。已有配置时，将相应字段合入现有的 `testbeds` 和 `test_models`。

```yaml
testbeds:
  lab_a:
    devices:
      - name: main
        serial: "YOUR_SERIAL"
        driver: adb

test_models:
  dynamic_model:
    runner:
      case_dir: tests/dynamic
      rounds: 1
```

在用例目录 `tests/dynamic/conftest.py` 加载动态模型插件。若上级 `tests/conftest.py` 已加载通用插件，这里只写第二项。

```python
pytest_plugins = [
    "exfw.pytest_framework.plugin",
    "exfw.models.dynamic.dynamic_pytest.plugin",
]
```

已有动态用例时直接选用。初次上手可以新建 `tests/dynamic/test_settings.py`，用下面的例子从桌面启动系统设置并采集启动 Trace。

```python
from exfw.models.dynamic import DynamicCase


class TestSettings(DynamicCase):
    def test_launch(self):
        self.device.home()
        self.step("启动系统设置")
        with self.tracer.collect(self.device.serial, name="AppLaunch1", description="启动系统设置"):
            self.device.start_pkg("com.android.settings")
```

用例可以用 `self.step()` 记录步骤和截图，通过 `self.page_waiter` 检查页面。Trace 使用 `self.tracer.collect()` 包住需要测量的操作，命名和动作示例见 [动态模型用例规范](../../../../docs/agent_case_profile.md)。

## 本地调试

```powershell
# 查看能收集到哪些用例
uv run python -m pytest tests/dynamic --collect-only -q

# 只跑一个方法，在终端看步骤日志
uv run python -m pytest tests/dynamic/test_settings.py::TestSettings::test_launch --testbed lab_a --log-cli-level=INFO

# 在一个测试床上把整个目录跑两轮，结果保存到独立目录
uv run python -m pytest tests/dynamic --testbed lab_a --rounds 2 --output-dir results
```

| pytest 参数 | 用途与默认值 |
| --- | --- |
| `--project-config PATH` | 指定项目 YAML。省略时从 pytest 项目根目录向上查找 `project.yaml`。 |
| `--testbed NAME` | 选择一个测试床。配置里只有一个测试床时可省略，配置多个时必填。 |
| `--rounds N` | 重复执行整组选中的用例。省略时执行一遍并进行用例级采集。显式传 `1` 或更多轮时，也会采集轮次级日志。 |
| `--output-dir PATH` | 会话输出父目录。默认是配置文件旁的 `outputs`，会话产物保存到 `<父目录>/<测试床名>/`。 |
| `--dynamic-analysis=true\|false` | 解析性能日志和 Trace，默认 `true`。设为 `false` 时仍采集原始产物。 |
| `--dynamic-upload=true\|false` | 向结果服务上传，默认 `false`。开启上传要求同时开启解析、可连接结果服务。 |
| `--log-cli-level=INFO` 或 `DEBUG` | 实时输出步骤或更详细的模块日志。 |
| `--collect-only -q` | 列出选中的用例。收集检查时请省略 `--rounds`，以免触发轮次调度。 |

直接运行 pytest 时，解析和上传使用上表中的命令行开关。用例产物位于会话目录下的 `round_001/` 等轮次目录。失败堆栈和详细日志可在 `execution.log` 查看，执行状态在 `session_result.json`，解析明细在 `parsed_results.json`。同一测试床重复调试会复用原会话目录，保留历史时请指定新的 `--output-dir`。

如果 pytest 提示无法识别 `--dynamic-analysis` 或 `--dynamic-upload`，检查命令的用例路径能否加载上面的 `conftest.py`。

## 批量测试

```powershell
uv run python -m exfw.models.dynamic.runner

# 使用一份独立的项目配置
uv run python -m exfw.models.dynamic.runner --project-config lab.yaml
```

runner 默认从当前目录向上找 `project.yaml`。它会给 YAML 中每个测试床启动一个 pytest 子进程。各测试床必须使用独立设备，主设备必须在线。归档型号优先取测试床中 `main` 设备的 `model`，省略时通过 ADB 读取。

runner 从 `test_models.dynamic_model` 读取下列配置。路径类配置的相对路径以项目 YAML 所在目录为基准。

| YAML 字段 | 用途与默认值 |
| --- | --- |
| `runner.case_dir` | 已存在的用例目录，默认 `tests/dynamic`。 |
| `runner.rounds` | 轮数。正式测试可显式设为 `1` 或更多，以启用轮次级采集。省略时执行一遍，只进行用例级采集。 |
| `runner.output_dir` | 所有批次的输出父目录，默认 `outputs`。 |
| `runner.name` | 可选的批次名称，如 `通知栏复测`。填写后允许合跑不同型号、不同版本或版本号为空的主设备。省略时要求归档型号一致，且所有主设备上报相同的非空版本号。 |
| `runner.generate_report` | 是否自动生成 Excel，默认 `true`。 |
| `analysis.enabled` | 是否解析，默认 `true`。 |
| `upload.enabled` | 是否上传，默认 `false`。设为 `true` 时要求同时开启解析，并能访问结果服务。服务地址配置见 [server_config.py](server_config.py)。 |

旧配置请将 `runner.test_path` 改为 `runner.case_dir` 并填写目录。原 `runner.test_name` 改为可选的 `runner.name`。

批次保存到 `<output_dir>/<归档型号>/<版本号或自定义名称>_<时间戳>/`。多个归档型号合跑时，例如 `outputs/mixed_models/通知栏复测_20261204_143000/`，各测试床仍有独立子目录。批次根目录的 `task_result.json` 按测试床记录归档型号和设备上报的版本，批次级对应字段仅在各设备取值一致时填写。批次性能报告汇总本批次所有测试床的数据。

runner 在终端显示各测试床的执行进度，结束后打印失败用例和批次目录。同名批次会报错。

## 查看结果和生成报告

打开 runner 打印的批次目录。

| 文件或目录 | 内容 |
| --- | --- |
| `execution_report.html` | 用例执行汇总，可查看失败详情及采集、解析和上传状态。 |
| `performance_report.xlsx` | 批次性能指标。自动生成使用各测试床的本地解析结果，无需上传。已有可用指标时，部分用例失败也可出报告。关闭解析或没有可用指标时会跳过。 |
| `task_result.json`、`runner.log` | 批次任务清单、runner 调度及异常详情。 |
| `<测试床名>/` | 设备信息、会话日志和结果，以及各轮用例的 Trace、日志和截图。 |

汇总页的性能雷达动效以框架记录的操作作为总次数：启退使用 `start_app`、`start_pkg` 和手势 `home(method="swipe")`，下拉通控使用 `open_control` 和 `open_notification`，桌面滑动和下拉搜索分别使用 `home_slide` 和 `home_search_slide`。负一屏用 `self.device.hiboard_slide(direction=Direction.RIGHT)` 滑入、`Direction.LEFT` 滑出，两个方向合并统计。卡顿分档和千小时指标的计时仍来自性能雷达。历史结果缺少对应操作记录时，总动效次数显示 0，百次指标显示 `-`。

可以关闭 `runner.generate_report` 后择时手动出 Excel。将要合并的设备会话目录放到同一个父目录，再把父目录传给报告命令。每个设备目录包含 `session_result.json` 和本地解析结果 `parsed_results.json`。单设备也传其父目录。汇总页的总测试时间取设备会话中的最长用时，通过率按所有设备的通过用例数和总用例数合并计算。

执行结果 HTML 使用 runner 批次目录及其中的 `task_result.json`。

```powershell
$batchDir = "outputs/BVL-AN00/11.0.0.115_20261130_143000"
uv run python -m exfw.models.dynamic.report --task-dir $batchDir --output "$batchDir/round_1.xlsx" --round 1
uv run python -m exfw.models.dynamic.result.execution_html --task-dir $batchDir
```

| Excel 报告参数 | 用途与默认值 |
| --- | --- |
| `--task-dir PATH` | 必填。传入设备会话目录的父目录，扫描下一级目录中的 `session_result.json`。 |
| `--output PATH` | 必填。Excel 文件路径。 |
| `--source local\|server` | 默认 `local`，读取本地解析结果。指定 `server` 时按会话中的 task ID 查询已上传的结果。 |
| `--serial SN` | 只纳入指定主设备，可重复传入。默认包含全部设备。 |
| `--round N` | 只纳入指定轮次。默认包含全部轮次。 |

出 Excel 时也会按筛选范围重建对应测试床的 `bd_jank/`，用于查找发生卡顿用例的候选 Trace。

## 可选设置

- 步骤截图通过 `test_models.dynamic_model.steps` 配置。`screenshot` 默认 `true`，`picture_dir` 默认 `pictures`，`filename_max_length` 默认 `80`。
- 模拟键盘点击时，`self.keyboard_factory(self.device)` 默认从用例旁的 `resources/keyboard/<device.model>/` 读取资源。需要另选位置时，可在测试套中覆盖模块级 `dynamic_keyboard_resources_dir` fixture。
- 日志采集项和解析映射由模型内部维护。[采集说明](capture/README.md) · [解析配置](analyse/profile.yaml)
- 可对历史结果重解析。报告展示平台的后续设计也有单独的交接资料。[维护工具](tools/README.md) · [报告平台交接](../../../../docs/report_platform_handoff.md)
