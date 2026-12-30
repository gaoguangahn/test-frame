# exfw.pytest_framework 通用 pytest 扩展

`exfw.pytest_framework` 是 EXFW 的通用 pytest 能力层，只放和具体测试模型无关的能力。

它负责：

- 读取项目配置，构造本次运行的 `RunConfig`；
- 提供设备配置、设备连接、产物目录和日志等通用 fixtures；
- 在 `session_result.json` 中输出统一的用例结果；
- 提供通用步骤标记 `Step()`；
- 支持按测试套多轮执行；
- 为业务测试模型提供 round 生命周期扩展点。

动态模型、回放模型等业务逻辑与专属配置留在各自模型内。

本仓库采用 pytest 的 `--import-mode=importlib`，允许不同目录使用同名用例文件。跨文件共享代码请使用明确的模块路径或就近定义 fixture。默认收集跳过已迁出的 `tests/ui_adaptation` 目录。

配置文件、设备和模型的校验规则见[项目配置](#项目配置)。动态用例在创建任务目录前校验采集、解析、上传和步骤配置，普通用例不读取这些动态选项。

---

## 目录结构

```text
exfw.pytest_framework/
  __init__.py
  plugin.py
  base_case.py
  device_case.py
  step.py

  core/
    runtime.py
    config_loader.py
    artifacts.py
    logging_setup.py
    path.py

  fixtures/
    run_config.py
    devices.py
    rounds.py
    logging.py
    artifacts.py
    ai.py
    steps.py

  hooks/
    case_results.py

  rounds/
    tasks.py
    runner.py
    scheduler.py

```

### 顶层文件

| 文件 | 职责 |
|---|---|
| `plugin.py` | pytest 插件入口：注册命令行参数、读取配置、初始化运行时、加载 fixtures/hooks、注册 round scheduler。 |
| `base_case.py` | 通用测试基类，只注入不主动连接设备的通用上下文。 |
| `step.py` | 通用 `Step()` 步骤记录能力。 |
| `__init__.py` | 对外导出常用对象。 |

### `core/`

| 文件 | 职责 |
|---|---|
| `runtime.py` | 定义 `RunConfig`、`DeviceSpec` 和 pytest stash key。 |
| `config_loader.py` | 在[项目配置](../project_config.py)基础上校验设备列表并选择测试床。 |
| `artifacts.py` | 构造 run/case 级产物目录和用例结果路径。 |
| `logging_setup.py` | 初始化 `exfw` logger 的控制台和文件输出。 |
| `path.py` | 路径、文件名安全化工具。 |

### `fixtures/`

| 文件 | 提供能力 |
|---|---|
| `run_config.py` | `run_config`、`testbed_name`、`output_dir`。 |
| `devices.py` | `device_specs`、`device_session`、`devices`。 |
| `rounds.py` | `current_round`。 |
| `logging.py` | `test_logger`。 |
| `artifacts.py` | `case_artifacts`。 |
| `ai.py` | `device_agent_factory`，按本次会话、设备和用例管理 AI 执行产物，由测试模型传入驱动。 |
| `steps.py` | 当前用例的通用 Step 记录器，将步骤写入 session 中的用例结果。 |

### `hooks/`

| 文件 | 职责 |
|---|---|
| `case_results.py` | 监听 pytest 用例报告，更新 session 中的用例结果。 |

### `rounds/`

| 文件 | 职责 |
|---|---|
| `tasks.py` | 定义 `RoundContext` 和 `RoundTask` 协议。 |
| `runner.py` | 管理 round 生命周期任务，执行 `before_round()` / `after_round()`。 |
| `scheduler.py` | 仅显式启用整套调度时接管 pytest 循环并管理轮次生命周期。 |

## 如何启用

在项目或测试套的顶层 `conftest.py` 注册通用插件。

```python
pytest_plugins = [
    "exfw.pytest_framework.plugin",
]
```

动态模型在同一顶层文件追加 `exfw.models.dynamic.dynamic_pytest.plugin`，子目录勿重复声明 `pytest_plugins`。插件可一起加载，服务按筛选后的用例启用。混合目录可只收集，运行时按路径或 `-k` 选择同一种布局。只收集、空选择或通常的收集失败不会创建任务目录。

### 如何组织 fixture

| 复用范围 | 放置位置 |
|---|---|
| 单个类或文件 | 类内或当前文件的普通 `@pytest.fixture` |
| 同一目录树的多个文件 | 最近的公共目录下的 `conftest.py`，子目录可覆盖，兄弟目录互不影响 |
| 每条模型用例都需要的设备能力 | 模型基类继承 `DeviceCase`，在基类 fixture 中创建和释放模型对象 |
| 命令行参数、收集钩子、整轮任务或会话报告 | 需要时才写独立插件，在测试套顶层注册 |

例如，只有亮度目录中的部分用例需要暂时关闭自动亮度。把准备和恢复放在该目录的 `conftest.py` 中。

```python
import pytest


@pytest.fixture
def manual_brightness(request):
    display = request.instance.device.display
    original = display.get_auto_brightness()
    try:
        display.set_auto_brightness(False)
        yield
    finally:
        display.set_auto_brightness(original)
```

在 `DisplayCase` 子类的方法参数中请求 `manual_brightness` 即可。普通函数级 fixture 运行时，基类已经注入设备和模型能力，可用 `request.instance.step(...)` 记录步骤。类内 fixture 可直接使用 `self`。`yield` 后的恢复先于模型资源释放。新增此类业务 fixture 无需声明 `_inject_*` 或 `step_recorder`，也无需改顶层插件列表。

---

## 命令行参数

`exfw.pytest_framework.plugin` 注册以下参数：

| 参数 | 说明 |
|---|---|
| `--project-config PATH` | 项目 YAML 路径；默认从 pytest 根目录向上查找 `project.yaml`。 |
| `--testbed NAME` | 设备用例单床自动选，多床需显式指定。无设备用例可不选。 |
| `--task-id ID` | 为外部批次中的各床传入同一任务 ID，并分床写入。省略时自动生成 ID。 |
| `--exfw-rounds N` | 通用、显示模型和调试回放按整套执行 N 轮，N 为正整数。 |

通用模型可在 YAML 顶层设置 `execution: {output_dir: artifacts, name: demo}`。通用与显示模型需要整套多轮时，请将以前依赖全局 `execution.rounds` 的启动命令改为以下形式。

```bash
pytest tests/generic --project-config project.yaml --testbed lab_a --exfw-rounds 3
```

---

## 项目配置

加载 EXFW 插件时必须有项目配置文件。默认从 pytest 根目录向上查找 `project.yaml`，也可用 `--project-config PATH` 指定其他文件。YAML 中的相对路径以文件所在目录为基准。

普通无设备测试最小配置为 `{}`，空文档也按 `{}` 处理。顶层只允许 `execution`、`testbeds` 和 `test_models`。下面是单床设备用例的配置示例。

```yaml
testbeds:
  lab_a:
    devices:
      - name: main
        serial: "YOUR_SERIAL"
        model: BVL
        driver: adb
```

### 通用字段

| 字段 | 说明 |
|---|---|
| `execution.output_dir` | 输出根目录，默认 `outputs`。 |
| `execution.name` | 单级任务目录名。直接 pytest 省略时自动生成唯一目录，动态 runner 必填。 |
| `execution.rounds` | 可省略。填写时必须是正整数。动态正式执行默认一轮，通用和显示模型仅按 `--exfw-rounds N` 启用整套调度。 |
| `testbeds.<name>.devices` | 测试床设备列表。 |
| `devices[].name` | 设备逻辑名称，例如 `main`。 |
| `devices[].serial` | 设备序列号。 |
| `devices[].model` | 可选的设备型号。 |
| `devices[].driver` | 设备驱动类型，例如 `adb`。 |

加载时拒绝重复的 YAML 键。Pydantic v2 按字段严格校验。看到「配置校验失败，共 N 项」时，按文件名和每行字段路径修正。看到「未知配置项」时，先检查拼写、缩进和旧版字段。

- 写 `rounds: 2`，省略时删除整行。`rounds:`、`null`、`0`、`"2"` 和布尔值都会报错。开关请写 `true` 或 `false`，带引号的字符串会报错。
- 设备角色和序列号使用首尾无空格的非空字符串。同一床内角色和序列号各自唯一。纯数字序列号用引号包住，驱动须有实际连接实现。

### 业务模型扩展配置

模型在 `test_models` 下定义自己的配置段。需要独立插件的模型通过 `read_run_config(session, schema)` 同时取得通用运行参数和校验后的项目配置。以下片段开启动态模型的步骤截图。

```yaml
test_models:
  dynamic_model:
    steps:
      screenshot: true
```

模型专属字段由对应模型校验。动态模型的正式批次、调试和旧配置迁移见[动态模型使用指南](../models/dynamic/README.md)。

---

## 通用 fixtures

### `run_config`

类型：

```python
RunConfig
```

包含本次运行配置：

```python
run_config.config_path
run_config.testbed_name
run_config.device_specs
run_config.output_dir
run_config.task_name
run_config.rounds
```

用法：

```python
def test_config(run_config):
    assert run_config.output_dir is not None
```

---

### `testbed_name`

当前选择的测试床名称，未选择时为 `None`。

```python
def test_env(testbed_name):
    print(testbed_name)
```

---

### `output_dir`

本次执行产物输出根目录。

```python
def test_output(output_dir):
    print(output_dir)
```

---

### `device_specs`

只返回设备静态配置，不连接设备。

```python
def test_specs(device_specs):
    for spec in device_specs:
        print(spec.name, spec.serial, spec.driver)
```

适合只需要读取设备配置、不需要实际操作设备的用例或插件。

---

### `device_session`

session 级设备连接集合，复用相同 SN 的驱动，并在会话结束时逐台释放。设备层本身只提供单设备连接和能力。

```python
def test_session(device_session):
    ...
```

一般业务用例不需要直接使用它，优先使用 `devices`。

---

### `devices`

逐台尝试连接当前测试床配置的设备，返回按设备角色访问的映射。

```python
Mapping[str, AdbDriver]
```

示例：

```python
def test_device(devices):
    main = devices["main"]
    main.home()
```

`devices` 在会话首次使用时完成连接。某台设备连接失败时会记录原因，其余设备继续初始化。访问连接失败的角色时会抛出 `DeviceUnavailableError`。

---

### `current_round`

当前轮次编号。

通用会话默认是 `None`。启用整套调度后从 1 开始，动态模型未启用整套调度时仍保留编号 1。

```python
def test_round(current_round):
    print(current_round)
```

---

### `case_artifacts`

当前用例产物路径。

类型：

```python
CaseArtifacts
```

字段：

```python
case_artifacts.root_dir
case_artifacts.run_dir
case_artifacts.case_dir
case_artifacts.round_no
case_artifacts.repeat_no
case_artifacts.case_id
```

示例：

```python
def test_artifacts(case_artifacts):
    path = case_artifacts.case_dir / "custom.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("hello", encoding="utf-8")
```

---

### `test_logger`

当前用例专属 logger。

```python
def test_log(test_logger):
    test_logger.info("开始执行用例")
```

日志会继承 `exfw` logger 的 handler，写入框架日志文件。

---

日志与 Trace 的具体采集由各测试模型负责。动态模型通过自己的采集服务提供 `self.tracer`；通用 pytest 层不创建或管理采集器。

---

## 通用 Step 能力

### 用法

```python
from exfw.pytest_framework import Step


def test_demo():
    Step("启动应用")
    Step("点击登录", op_type="click", target="登录按钮")
```

`Step()` 支持任意额外字段：

```python
Step("滑动列表", op_type="swipe", direction="up")
```

这些字段会原样写入 step 记录。

### 记录内容

当前通用 Step 默认记录：

```json
{
  "index": 1,
  "description": "启动应用",
  "timestamp": 1780000000.123
}
```

加了 extra 后：

```json
{
  "index": 2,
  "description": "点击登录",
  "timestamp": 1780000001.456,
  "op_type": "click",
  "target": "登录按钮"
}
```

### 输出位置

`session_result.json` 中相应用例会包含：

```json
{
  "steps": [
    {
      "index": 1,
      "description": "启动应用",
      "timestamp": 1780000000.123
    }
  ]
}
```

此外也会写入 `user_properties.exfw_steps`，方便 pytest 报告或其他插件读取。

### 设计边界

通用 `Step()` 只记录通用信息，不做设备截图、不做业务上传、不做动态模型解析。

如果业务模型需要增强，可以在自己的基类中封装：

```python
from exfw.pytest_framework import DeviceCase, Step


class ExampleCase(DeviceCase):
    def step(self, description: str, **extra):
        # 业务增强，例如截图
        return Step(description, **extra)
```

---

## 通用 BaseTestCase

`BaseTestCase` 是可选基类，不会主动连接设备。

它注入以下通用上下文：

```python
self.run_config
self.testbed_name
self.output_dir
self.current_round
self.case_artifacts
self.test_logger
```

示例：

```python
from exfw.pytest_framework import BaseTestCase, Step


class TestDemo(BaseTestCase):
    def test_demo(self):
        self.test_logger.info("开始")
        Step("执行步骤")
        assert self.current_round is None or self.current_round >= 1
```

注意：`BaseTestCase` 不注入 `devices`，因为连接设备是有副作用的。需要设备的用例应显式声明 fixture：

```python
class TestDevice(BaseTestCase):
    def test_device(self, devices):
        main = devices["main"]
        main.home()
```

### 设备用例 DeviceCase

`GenericCase`、`DisplayCase` 和 `DynamicCase` 都继承 `DeviceCase`。`self.devices` 与测试方法注入的 `devices` 是同一份原始驱动映射。默认的 `self.device` 优先取 `main`，缺少 `main` 时可取唯一设备。多机且没有 `main` 时，通用用例可按角色使用 `self.devices`。

[AW 的等待器和弹窗处理器](../aw/README.md#页面等待与遮挡)由用例、业务 fixture 或模型按需创建，可分别绑定多台设备。`DeviceCase` 不持有这两个实例。

直接继承 `DeviceCase` 时，`self.device` 的类型是 `AdbDriver`。需要包装主机的模型通过类型参数声明包装类型，并覆写 `device` 属性。例如 `DynamicCase(DeviceCase[DynamicDevice])` 要求配置 `main`，为每条用例创建独立的 `DynamicDevice`。动态用例继续继承 `DynamicCase` 即可。

只有 `DynamicCase` 默认提供主机的 `self.page_waiter` 和 `self.popup_handler`，两者共用当前用例的包装设备。辅助机经 `self.devices["辅助角色名"]` 使用原始 AW 能力。

---

## Session 和用例结果

每次实际运行会在会话目录写入 `session_result.json`。通用模型使用版本 3 的 `case` 布局。以下只列出部分字段。

```json
{
  "schema_version": 3,
  "artifact_layout": "case",
  "task_id": "demo",
  "summary": {"total": 1, "passed": 1},
  "cases": [{
    "case_id": "test_demo_53ca8fa1",
    "nodeid": "tests/test_demo.py::test_demo",
    "outcome": "passed",
    "steps": [],
    "artifacts": {"case_dir": "test_demo_53ca8fa1"},
    "extensions": {}
  }]
}
```

每次执行一条记录。只在实际启用时保存 `round` 与 `repeat`。同一次执行的 setup、call、teardown 合为最终结果，setup 失败或跳过时也会记录。模型用 `update_case_extension` 补充信息时，传入本次的 `round_no`、`case_id`、原始 nodeid 及 `repeat=case_artifacts.repeat_no`。动态模型继续使用版本 2 的 `round` 布局和 `rounds[].cases[]`。

### 结果何时写入

[SessionResultStore](result/store.py) 在执行前创建空会话，收到每条用例的 teardown 报告后保存最终结果，会话结束时保存退出码和耗时。每次保存都用同目录临时文件原子替换完整的 `session_result.json`。

`update_case_extension`、`update_round_extension` 和 `update_extension` 默认将扩展字段暂存在内存中，随下一次 `set_case()` 或 `finish()` 一并写入。更新时传入 `flush=True` 可立即保存本次更新和此前暂存的内容，例如在释放 Trace 前写入采集清单。保存失败时，内存仍保留此前暂存的内容。进程意外退出时，上一次成功保存的文件仍可读取，尚在内存中的更新可能丢失。

---

## 多轮执行能力

通用会话默认使用 pytest 原生循环。使用 `--exfw-rounds 2` 会让整套用例跑两轮。动态 pytest 正式执行和 runner 使用 `execution.rounds`，省略等同于 `1`。是否执行轮级和用例级性能采集由动态模型的 `capture.enabled` 决定。

每轮为普通测试方法重新创建用例实例，隔离上轮的实例属性、捕获输出、步骤和报告属性。需要跨轮复用设备连接等资源时使用 session 级 fixture。

公共插件按 `RunConfig.rounds` 决定是否启动轮次调度。`artifact_layout` 只决定结果格式。动态插件在用例筛选后校验主设备和调度约束，配置按床归档的路径，并把最终运行配置交给公共插件。其他设备模型一般直接使用公共默认值。

加载 `-p exfw.debug.plugin` 后默认执行一遍。复现跨轮问题时用 `--exfw-rounds N` 指定本次调试轮数，无需改 YAML。调试在首错后停止并执行清理。动态调试还会关闭性能采集、解析和上传。

通用模型可在单条测试方法上加 `@pytest.mark.exfw_repeat(3)`，框架通过 pytest 参数化连续执行三次。同一业务参数的重复执行共用一个逻辑用例目录，原始 nodeid 保留重复序号。只重复一个操作时可以在脚本内循环，整条用例仍只有一份结果。

```python
import pytest

@pytest.mark.exfw_repeat(3)
def test_search(case_artifacts):
    assert case_artifacts.repeat_no in (1, 2, 3)
```

开启两轮且只有 B 重复三次时，每轮执行 A、B、B、B、C，两轮共十条结果。配置为单次重复时按普通用例执行。

执行顺序：

```text
Round 1:
  RoundTask.before_round()
  执行全部测试用例
  非 session fixture teardown
  RoundTask.after_round()

Round 2:
  RoundTask.before_round()
  执行全部测试用例
  非 session fixture teardown
  RoundTask.after_round()

所有 round 结束：
  session fixture teardown
```

### fixture 生命周期目标

普通用例结束：

```text
用例 call 结束
-> function fixture teardown
-> 必要时 class/module fixture teardown
-> 继续下一个用例
```

每轮结束：

```text
最后一个用例结束
-> function fixture teardown
-> 必要时 class/module fixture teardown
-> RoundTask.after_round()
```

全部轮次结束：

```text
最后一轮最后一个用例结束
-> function fixture teardown
-> 必要时 class/module fixture teardown
-> RoundTask.after_round()
-> session fixture teardown
-> device_session.close()
```

### 技术说明

`scheduler.py` 使用 pytest 的内部 setup state：

```python
session._setupstate.teardown_exact(session)
session._setupstate.teardown_exact(None)
```

这是为了在自定义 `pytest_runtestloop` 中精确控制 fixture teardown 顺序：

- round 结束前清理非 session fixture；
- `RoundTask.after_round()` 执行时保留 session fixture；
- 所有 round 完成后再清理 session fixture。

修改这里时需要特别谨慎。

---

## RoundTask 扩展点

业务插件可以注册 round 生命周期任务。

实现协议：

```python
from exfw.pytest_framework.rounds.tasks import RoundContext


class MyRoundTask:
    @property
    def name(self) -> str:
        return "my_round_task"

    def before_round(self, context: RoundContext) -> None:
        ...

    def after_round(self, context: RoundContext) -> None:
        ...
```

注册：

```python
from exfw.pytest_framework.rounds.runner import get_or_create_round_task_runner


def pytest_configure(config):
    runner = get_or_create_round_task_runner(config)
    runner.add_task(MyRoundTask())
```

`RoundContext` 当前包含：

```python
context.run_config
context.round_no
context.rounds
```

不要让业务 task 直接依赖 pytest stash key；优先通过 `RoundContext` 获取需要的通用信息。

---

## 产物目录规则

通用会话在 `<output_dir>/<任务名>/` 保存 `execution.log` 和 `session_result.json`。根目录默认是 YAML 所在目录下的 `outputs`。任务名省略时自动分配独立目录，显式命名时禁止覆盖。调试使用 `debug_runs/<独立编号>/`。

| 运行方式 | 用例附件相对路径 |
| --- | --- |
| 普通单床或无设备 | `<case_id>/` |
| 单条重复 | `<case_id>/repeat_001/` |
| 整套多轮 | `round_001/<case_id>/` |
| 两者组合 | `round_001/<case_id>/repeat_001/` |
| 外部多床批次 | 在上述路径前增加 `<床名>/`，每床独立保存日志和会话结果 |
| 动态用例 | 保留 `<床名>/round_001/<case_id>/`，单床和省略轮数也保留 |

`case_id` 来自用例名和逻辑 nodeid 的短摘要。测试和模型只需向 `case_artifacts.case_dir` 写入。目录按需创建，额外产物可登记到 `case_artifacts.directories["名称"]`，结果中按会话目录保存相对路径。使用 AI 时 `ai/` 记录按用例与重复序号区分，同一用例跨轮复用。

---

## 边界约定

### exfw.pytest_framework 应该包含

- pytest 插件入口；
- 通用命令行参数；
- 通用配置读取；
- 通用运行上下文；
- 通用 fixtures；
- 通用 result 输出；
- 通用 Step 记录；
- 通用多轮执行调度；
- 业务插件可复用的 round task 扩展点；
- 通用设备连接 fixture。

### exfw.pytest_framework 不应该包含

- 动态模型专属解析逻辑；
- 动态模型上传协议；
- 动态模型服务器接口；
- 动态模型截图策略；
- 回放模型专属恢复策略；
- 具体业务 case 的判断逻辑。

新增模型先按[复用范围](#如何组织-fixture)组织 fixture，动态模型的整轮采集和会话上报按需由独立插件处理。

---

## AI 修改注意事项

后续使用 AI 修改本目录时，请遵循以下规则：

1. **不要把业务模型逻辑写进 `exfw.pytest_framework`**  
   动态模型、回放模型等业务逻辑应放在各自目录中。

2. **不要让通用 fixture 默认连接设备**  
   `devices` 是显式使用才连接设备。`BaseTestCase` 不应自动注入设备对象。

3. **不要随意改 `scheduler.py` 的 fixture teardown 逻辑**  
   多轮执行依赖 `nextitem=session` 和 `session._setupstate.teardown_exact(...)` 控制生命周期。

4. **RoundTask 使用 `RoundContext` 作为边界**  
   业务 task 不应直接读取 pytest stash key。

5. **业务配置放在自己的 namespace**  
   例如 `test_models.dynamic_model`。公共层校验执行参数和测试床，业务字段由对应模型校验。

6. **通用 Step 保持轻量**  
   通用 `Step()` 只记录描述、时间和 extra 字段。截图、上传、业务统计应由业务模型封装。

7. **产物路径统一通过 `case_artifacts` 构造**  
   不要在业务代码中手写和 pytest nodeid 强绑定的目录规则。

8. **修改 result 结构时同步更新本文档**  
   `session_result.json` 是业务模型和报告工具的重要接口。

9. **新增框架通用 fixture** 时放到 `fixtures/`，新模块由公共插件注册。

10. **新增通用能力前先确认是否真的通用**  
    模型专属能力放在模型基类或本地 fixture 中，确需 pytest 钩子时再引入插件。

## 日志输出

`execution.log` 是每个会话的运行日志，记录 DEBUG 及以上的标准日志，时间精确到秒。轮次切换和用例开始各有独立的提示，失败记录包含完整 nodeid、阶段和堆栈。模块可以使用 `logging.getLogger(__name__)`，用例可以使用 `test_logger` 和 `self.step()`。调试时默认实时显示 INFO。动态模型 runner 的终端显示各设备进度和失败清单，子进程异常退出的诊断写入批次目录的 `runner.log`。每次运行会覆盖同目录的运行日志，需保留历史时请使用独立输出目录。

## 失败定位

直接执行 pytest 时默认实时显示 INFO 和短堆栈。可用 `--log-cli-level=DEBUG` 看动作、采集与解析细节，使用 `--tb=long` 或 `--tb=no` 控制终端堆栈。每台设备的 execution.log 同时保留 DEBUG、阶段失败摘要、短堆栈、失败阶段捕获的 stdout/stderr 和最终计数。

session_result.json 中每个用例的 failure 保存 phase、type、message、file、line 和 code。成功或跳过时为 null。call 优先取测试文件里的调用行，setup 和 teardown 取异常位置。多个阶段同时失败时以首个失败为主，longrepr 按阶段保留详细异常链。steps 是过程记录，不用最后一个步骤推断失败位置。

异常继续向上传递时用 add_note 补充当前操作，或用 raise ... from ... 保留原因。不要逐层打印堆栈。轮询仅记录等待结果，后台任务等无法上抛的异常在边界记录。日志、源码和截图可能含业务数据，对外发送前需脱敏。
