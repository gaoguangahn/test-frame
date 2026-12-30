# EXFW · Android 自动化测试框架

EXFW 基于 pytest。测试人员在项目配置中定义测试床，在 Python 用例中按角色操作手机。框架统一记录步骤、日志和执行结果，各测试模型提供自己的用例入口。

| 要做什么 | 从哪里开始 |
| --- | --- |
| 在 Agent 中描述用例，按需连接手机生成脚本 | [本地 MCP 和生成指引](docs/ai/README.md) |
| 调试失败用例，保留截图和控件树，修改后复跑 | [Debug 插件与 Skill](.agents/skills/generate-case/references/execution.md) |
| 写一条手机操作用例或重复执行 | 本页「运行第一条设备用例」 |
| 查找设备操作、页面等待、弹窗处理的公共入口 | [AW 设备能力与扩展约定](src/exfw/aw/README.md) |
| 测启动、滑动等性能，采集 Trace，生成 Excel | [动态模型使用指南](src/exfw/models/dynamic/README.md) |
| 测显示亮度、环境光和温控，修改显示配置 | [显示模型使用指南](src/exfw/models/display/README.md) |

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

项目默认使用清华 PyPI 镜像。遇到包源连接或下载错误时，可用 `uv sync --default-index https://pypi.org/simple` 临时切到官方源。仅运行测试时，可用 `uv sync --no-dev` 跳过含 Windows 专用依赖的开发工具，后续启动命令相应使用 `uv run --no-dev`。动态模型已内置 [Trace 和日志解析引擎](src/exfw/models/dynamic/analyse/engine/README.md)。

运行手机用例前，安装 Android SDK Platform-Tools，将 `adb` 加入 PATH，在手机上开启 USB 调试并授权。执行 `adb devices`，确认目标序列号旁显示 `device`。

## 配置测试床

使用 EXFW 插件时必须有项目配置文件。默认读取 [project.yaml](project.yaml)，也可传 `--project-config PATH`。无设备的普通用例只需写 `{}`，空文档也按 `{}` 处理。顶层只接受 `execution`、`testbeds` 和 `test_models`，见[项目配置与校验](src/exfw/pytest_framework/README.md#项目配置)。

测试床是一起参与一次 pytest 会话的一组设备。下面将一台手机设为 `lab_a` 的主设备，请把 `YOUR_SERIAL` 换成 `adb devices` 中的实际序列号。

```yaml
testbeds:
  lab_a:
    devices:
      - name: main
        serial: "YOUR_SERIAL"
        driver: adb
```

`name` 是设备在用例中的角色，`model` 可选。通用设备用例通过 `self.device` 访问 `main` 或测试床内唯一的设备。多设备用例可以使用 `self.devices["角色名"]`。动态模型要求配置 `main`，主机业务动作使用 `self.device` 以保留统计，辅助机使用 `self.devices["辅助角色名"]`。某个角色连接失败时，框架记录原因，用例访问该角色时才报错。

## 运行第一条设备用例

本地业务用例放在 `tests/`，该目录默认由 Git 忽略。首次使用时创建下面两个文件，已有测试套可直接使用已有用例。

**`tests/conftest.py`** 加载通用插件，使 pytest 能识别框架参数和 fixture。

```python
pytest_plugins = ["exfw.pytest_framework.plugin"]
```

新增模型通常只需继承 `DeviceCase` 并定义自己的 fixture，无需改顶层插件列表。多个文件共用的准备和恢复放在最近的公共目录 `conftest.py`。需要会话钩子或整轮任务时才单独注册插件，见[如何组织 fixture](src/exfw/pytest_framework/README.md#如何组织-fixture)。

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

# 通用模型显式按整套跑两轮
uv run python -m pytest tests/generic --testbed lab_a --exfw-rounds 2
```

## 调试失败用例

加载 `-p exfw.debug.plugin` 后默认执行一遍。复现跨轮问题时追加 `--exfw-rounds 3` 即可按选中范围调试三轮，无需修改 YAML。调试在首个失败后停止，尽量在清理前保存 Activity、截图和控件树，每次使用独立输出目录。动态模型调试时关闭性能采集、解析和上传。

```powershell
uv run python -m pytest -p exfw.debug.plugin tests/generic/test_home.py::TestHome::test_return_home --testbed lab_a
```

也可以在 Agent 中使用 `debug-case`，根据失败日志和保留的手机现场修复用例并复跑。见[调试说明](.agents/skills/generate-case/references/execution.md)。

## pytest 常用参数

| 参数 | 用途与默认行为 |
| --- | --- |
| `--project-config PATH` | 指定 YAML 文件。省略时从 pytest 项目根目录向上查找 `project.yaml`。 |
| `--testbed NAME` | 每次 pytest 最多使用一个测试床。设备用例只有一床时自动选，多床时显式指定。 |
| `--task-id ID` | 由外部批次指定统一任务 ID，指定后各床分目录写入。 |
| `--exfw-rounds N` | 通用、显示模型和各模型的调试回放按整套执行 N 轮。动态模型正式执行只读 YAML 的 `execution.rounds`。 |
| `--log-cli-level=INFO` 或 `DEBUG` | 默认 INFO 显示业务步骤，DEBUG 查看模块细节。 |
| `--collect-only -q` | 仅列出选中的用例，便于核对目录、类名或测试方法名，不创建任务输出目录。 |

通用和显示模型默认执行一次，YAML 的 `execution.rounds` 对它们不启用整套轮次。需要多轮时用 `--exfw-rounds N`。在方法上使用 `@pytest.mark.exfw_repeat(3)` 可连续执行同一用例三次。与整套轮数同时使用时，每一轮都会重复三次。

默认终端使用短堆栈，传 `--tb=long` 可展开。详细异常链始终保存在 `session_result.json` 的 `longrepr` 中。以上述通用用例为例，每次正常运行都会在 `outputs/` 下创建唯一任务目录，保存会话日志和结果，有附件时按用例创建子目录。可用 `execution.output_dir` 和 `execution.name` 指定输出根目录和未占用的任务名。见[通用产物目录](src/exfw/pytest_framework/README.md#产物目录规则)。动态模型仍使用 `<任务>/<床名>/round_001/<用例>/`。

[动态模型](src/exfw/models/dynamic/README.md)正式执行默认一轮。批量 runner 必填 `execution.name` 和 `test_models.dynamic_model.runner.case_dir`。解析和上传可独立配置，关闭解析后仍可上传执行结果及采集文件清单。报告端的共享目录填在 `test_models.dynamic_model.upload.remote_output_dir`，见[报告上传说明](src/exfw/models/dynamic/upload/README.md)。

## 工程资料

- [框架架构图及介绍（PDF）](docs/exfw_architecture_zh.pdf)
- [通用 pytest 插件与 fixture](src/exfw/pytest_framework/README.md)
- [设备 AI 操作及模型配置](src/exfw/aw/ai/README.md)
