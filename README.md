# EXFW · Android 自动化测试框架

EXFW 基于 pytest。测试人员在项目配置中定义测试床，在 Python 用例中按角色操作手机。框架统一记录步骤、日志和执行结果，各测试模型提供自己的用例入口。

| 要做什么 | 从哪里开始 |
| --- | --- |
| 在 Agent 中描述用例，按需连接手机生成脚本 | [本地 MCP 和生成指引](docs/ai/README.md) |
| 调试失败用例，保留截图和控件树，修改后复跑 | [Debug 插件与 Skill](ai/guides/execution.md) |
| 写一条手机操作用例或重复执行 | 本页「运行第一条设备用例」 |
| 测启动、滑动等性能，采集 Trace，生成 Excel | [动态模型使用指南](src/exfw/models/dynamic/README.md) |
| 测显示亮度、环境光和温控，观察显示日志 | [显示模型使用指南](src/exfw/models/display/README.md) |

## 准备环境

以下命令在工程根目录的 PowerShell 中执行。项目使用 Python 3.12，`uv sync` 会创建 `.venv` 并安装依赖，之后用 `uv run` 执行命令即可。

```powershell
uv sync
uv run python --version
```

如果终端找不到 `uv`，可先运行下面的安装命令，重新打开终端，用 `uv --version` 确认后再同步依赖。[uv 官方安装说明](https://docs.astral.sh/uv/getting-started/installation/)

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

项目默认使用清华 PyPI 镜像。遇到包源连接或下载错误时，可用 `uv sync --default-index https://pypi.org/simple` 临时切到官方源。仅运行测试时，可用 `uv sync --no-dev` 跳过含 Windows 专用依赖的开发工具，后续启动命令相应使用 `uv run --no-dev`。本地依赖 `metric-parser` 来自[仓库的 vendor 目录](vendor/)。

运行手机用例前，安装 Android SDK Platform-Tools，将 `adb` 加入 PATH，在手机上开启 USB 调试并授权。执行 `adb devices`，确认目标序列号旁显示 `device`。

## 配置测试床

编辑工程根目录的 [project.yaml](project.yaml)。测试床是一起参与一次 pytest 会话的一组设备。下面将一台手机设为 `lab_a` 的主设备，请把 `YOUR_SERIAL` 换成 `adb devices` 中的实际序列号。

```yaml
execution:
  name: home-debug  # 每次运行指定未使用的任务名
  output_dir: outputs
  # rounds: 2      # 需要将整套用例重复两轮时启用

testbeds:
  lab_a:
    devices:
      - name: main
        serial: "YOUR_SERIAL"
        driver: adb
```

`name` 是设备在用例中的角色，`model` 可选。通用设备用例通过 `self.device` 访问 `main` 或测试床内唯一的设备。多设备用例可以使用 `self.devices["角色名"]`。某个角色连接失败时，框架记录原因，用例访问该角色时才报错。

## 运行第一条设备用例

本地业务用例放在 `tests/`，该目录默认由 Git 忽略。首次使用时创建下面两个文件，已有测试套可直接使用已有用例。

**`tests/conftest.py`** 加载通用插件，使 pytest 能识别框架参数和 fixture。

```python
pytest_plugins = ["exfw.pytest_framework.plugin"]
```

**`tests/generic/test_home.py`** 定义一个通用设备用例。

```python
from exfw.models.generic import GenericCase


class TestHome(GenericCase):
    def test_return_home(self):
        self.step("返回系统桌面")
        self.device.home()
```

```powershell
# 运行一个测试方法，实时看步骤日志
uv run python -m pytest tests/generic/test_home.py::TestHome::test_return_home --testbed lab_a --log-cli-level=INFO

# 运行整个目录；重复次数由 project.yaml 的 execution.rounds 控制
uv run python -m pytest tests/generic --testbed lab_a
```

## 调试失败用例

显式加载调试插件后，框架在首个失败时停止后续用例，并尽量在清理前保存 Activity、截图和控件树。每次调试使用独立的输出目录。

```powershell
uv run python -m pytest -p exfw.debug.plugin tests/generic/test_home.py::TestHome::test_return_home --testbed lab_a
```

也可以在 Agent 中使用 `debug-case`，根据失败日志和保留的手机现场修复用例并复跑。见[调试说明](ai/guides/execution.md)。

## pytest 常用参数

| 参数 | 用途与默认行为 |
| --- | --- |
| `--project-config PATH` | 指定 YAML 文件。省略时从 pytest 项目根目录向上查找 `project.yaml`。 |
| `--testbed NAME` | 一次 pytest 选择一个测试床。使用 `GenericCase` 时显式指定，名称对应 YAML 中的键。 |
| `--task-id ID` | 指定批次任务 ID，省略时自动生成。 |
| `--log-cli-level=INFO` 或 `DEBUG` | 默认 INFO 显示业务步骤，DEBUG 查看模块细节。 |
| `--collect-only -q` | 仅列出选中的用例，便于核对目录、类名或测试方法名，不创建任务输出目录。 |

输出位置、任务名和重复次数在 YAML 的 `execution.output_dir`、`execution.name`、`execution.rounds` 中配置。轮数省略时执行一遍，显式设为 `1` 也会启用轮次生命周期。

默认终端使用短堆栈，传 `--tb=long` 可展开。详细异常链始终保存在 `session_result.json` 的 `longrepr` 中。以上述配置和 `lab_a` 为例，打开 `outputs/home-debug/lab_a/execution.log` 可查步骤和失败堆栈，`session_result.json` 会随执行更新。各用例产物位于 `round_001/<用例目录>/` 等轮次目录。每次运行使用新的任务名，框架会拒绝覆盖已有任务目录。

动态模型的结果解析和上传可独立配置。关闭解析后仍可上传执行结果及采集文件清单。需要让报告端定位共享产物时，可配置 `execution.remote_output_dir`。见[报告上传说明](src/exfw/models/dynamic/upload/README.md)。

## 工程资料

- [框架架构图及介绍（PDF）](docs/exfw_architecture_zh.pdf)
- [通用 pytest 插件与 fixture](src/exfw/pytest_framework/README.md)
- [设备 AI 操作及模型配置](src/exfw/aw/ai/README.md)
- 修改框架后可运行 `uv run python -m pytest framework_tests -q`。[框架回归测试](framework_tests/)
