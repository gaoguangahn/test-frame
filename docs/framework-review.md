# EXFW 通用框架与动态模型职责评审

本文记录架构边界、动态模型回归基线和分阶段验收标准。第 1 至 4 阶段已落地并有离线回归。第 5 阶段的设备、调度和用例装配见[第二轮改造](#7-第二轮改造与验收)。真机与报告平台仍需单独验收。第 6 阶段按实际性能和安装需求开展。

- 动态模型内置解析引擎的迁移结果、从采集到 Excel 的任务划分及待修问题见[性能数据全流程评审](dynamic-performance-review.md)。
- 启动参数见[通用框架说明](../src/exfw/pytest_framework/README.md)。通用和显示模型整套多轮使用 `--exfw-rounds N`，单条用例重复使用 `@pytest.mark.exfw_repeat(N)`。动态模型正式执行继续使用 `execution.rounds`，调试跨轮时也用 `--exfw-rounds N`。
- 离线回归包括[动态基线](../tools/framework/test_dynamic_baseline.py)、[通用执行](../tools/framework/test_common_execution.py)、[结果读取](../tools/framework/test_result_layout.py)和[采集开关](../tools/aw/test_dynamic_capture_modes.py)。实际运行 pytest 与 runner，设备和外部服务由测试替代。

**通用框架默认跑一次 pytest 会话，按用例保存结果。** 模型按需使用设备、整套多轮或单例重复。动态模型继续按现有方式执行和归档。新增模型可以直接复用设备、步骤、异常、目录和结果能力，无须引入动态插件、配置或性能处理流程。

## 1. 动态模型必须保持的行为

以下各项是每一阶段的验收条件。相同配置、用例和设备条件下，先记录现有表现，改造后逐项对照。

| 范围 | 必须保持 |
| --- | --- |
| 用例与入口 | 现有脚本、继承方式、导入和 fixture 用法不变。直接 pytest、批量 runner 和调试入口继续可用。旧项目先按[配置迁移说明](../src/exfw/models/dynamic/README.md#配置校验与迁移)调整 YAML。用例仍通过 `self.case_artifacts.case_dir` 写文件 |
| 多床运行 | [runner](../src/exfw/models/dynamic/runner/main.py#L297) 默认给每个配置床启动独立的 pytest 进程，传入相同用例目录和批次 ID，各床分别执行完整测试套。保留原有并发、退出和中断处理，不做用例分片 |
| 执行顺序 | 保持设备准备、用例顺序、每轮前后处理、失败恢复和资源释放的时机。轮末清理函数、类和模块资源，会话设备可跨轮复用。已有脚本不会自动增加 repeat |
| 动作统计 | 继续由 [DynamicDevice](../src/exfw/models/dynamic/device/device.py) 和 [ActionStatsRecorder](../src/exfw/models/dynamic/device/action_stats.py) 统计。成功后按原规则计数，`swipe`、`home_slide` 按 `times` 计，`home` 仅手势返回计。等待和弹窗处理绑定本用例包装后的 `main`，弹窗点击沿用原口径，准备和恢复不额外计数 |
| 采集与调试 | 保持步骤截图、失败现场、Trace 区间、对时和采集记录落盘顺序。关闭采集时跳过对时、轮级及用例级性能采集、脚本 Trace 和解析，上传独立控制。调试默认执行一遍，显式 `--exfw-rounds N` 只覆盖本次调试轮数。调试时关闭采集、解析和上传，首个失败后正常清理 |
| 目录与报告 | 保留任务内的床、轮次、用例层级、文件名、用例 ID、相对路径、JSON 格式、报告统计口径和平台协议。历史数据仍可解析、汇总和补传。传入 `--task-id` 时仍由外部调度方负责结束平台任务 |

### 1.1 每个测试床都跑完整测试套

一个床可以有多台配合工作的设备。跨床并行的单位是完整的 pytest 会话。以两床、三个用例、两轮为例，各床独立推进。

| 测试床 | 第 1 轮 | 第 2 轮 | 计划执行次数 |
| --- | --- | --- | --- |
| lab_a | A → B → C | A → B → C | 6 |
| lab_b | A → B → C | A → B → C | 6 |

批次包含 2 个床任务，计划执行 12 次用例。汇总时保留每床结果，同名用例不能跨床去重。[runner](../src/exfw/models/dynamic/runner/result.py) 按床统计任务完成数。各床正常收尾时，即使用例失败，批次仍为 `completed`。若一床中断，保留其他床已完成的记录，批次标为 `interrupted`。用例通过率使用会话中的用例结果。

### 1.2 物理目录与轮次调度分别判断

| 动态模型的 `execution.rounds` | 每床执行 | 开启采集时的轮级任务 | 用例所在目录 |
| --- | --- | --- | --- |
| 省略或显式设为 `1` | 执行一整轮 | 启动、结束一次轮级采集 | `round_001/<用例>/` |
| 显式设为 `N > 1` | 整套按顺序跑 N 轮 | 每轮单独开始和结束 | `round_001/` 至对应的第 N 轮目录 |

动态模型即使只有一个床、只执行一次，仍保留床名和轮次目录。正式执行按 `test_models.dynamic_model.capture.enabled` 控制轮级和用例级采集。显式配置轮数时要求正整数，`null` 无效。

以下为[动态批量运行](../src/exfw/models/dynamic/README.md)的典型输出，展示一床的内部结构。采集、解析和报告文件仍按现有开关及实际数据生成。

```text
<output_dir>/<任务名>/
├── task_result.json
├── runner.log
├── execution_report.html
├── performance_report.xlsx
├── lab_a/
│   ├── execution.log
│   ├── session_result.json
│   ├── main_device_info.json
│   ├── parsed_results.json
│   ├── round_001/
│   │   ├── logs/
│   │   └── test_launch_<8位摘要>/
│   │       ├── pictures/
│   │       ├── logs/
│   │       └── traces/
│   └── round_002/
└── lab_b/
```

- 正式 runner 必填 `execution.name` 和 `test_models.dynamic_model.runner.case_dir`。已有同名任务目录时停止。直接 pytest 使用命名任务时允许不同床共用任务目录，拒绝覆盖同名床。单独 pytest 不生成批次清单。
- 动态 pytest 省略任务名时使用 `<输出根>/<自动生成的唯一任务目录>/<床名>/`。调试仍使用 `<输出根>/debug_runs/<独立编号>/<床名>/`。

## 2. 按职责复用现有实现

各模型继续共用仓库和主线，短期分支用于开发。公共代码不查询具体模型的插件名，不解释模型专用配置。以下分工沿用现有模块，无须新建一套继承体系。

| 环节 | 公共框架或可选能力 | 模型承担的工作 |
| --- | --- | --- |
| 运行入口 | [公共插件](../src/exfw/pytest_framework/plugin.py)处理项目文件、参数、会话和清理 | [动态插件](../src/exfw/models/dynamic/dynamic_pytest/plugin.py)识别选中的用例并接入 pytest 钩子，[运行时](../src/exfw/models/dynamic/dynamic_pytest/runtime.py)按会话装配服务 |
| 设备 | [设备会话](../src/exfw/pytest_framework/core/device_session.py)复用连接并统一释放，[设备集合](../src/exfw/pytest_framework/fixtures/devices.py)按角色提供驱动 | 动态要求 `main`，负责唤醒、尝试解锁、登记设备信息和[环境预置](../src/exfw/models/dynamic/preset/service.py)。公共连接保持设备当前状态 |
| 交互 | AW 提供驱动、[等待](../src/exfw/aw/verify/page_waiter.py)、[弹窗](../src/exfw/aw/popup/handler.py)、键盘、截图和日志等操作 | 动态负责主设备包装、桌面和负一屏等场景动作、计数口径及截图策略 |
| 调度与采集 | 默认用 pytest 原生循环。按需复用[整套调度](../src/exfw/pytest_framework/rounds/scheduler.py)和[轮次任务](../src/exfw/pytest_framework/rounds/runner.py) | 动态沿用现有轮数配置，决定[整轮采集](../src/exfw/models/dynamic/dynamic_pytest/round/round_capture.py)、[用例采集](../src/exfw/models/dynamic/capture/service.py)、对时和 Trace 范围 |
| 步骤与异常 | [Step](../src/exfw/pytest_framework/step.py)记录步骤，[阶段报告](../src/exfw/pytest_framework/hooks/case_results.py)保留首个失败和清理异常。[调试取证](../src/exfw/debug/plugin.py)与[回放引擎](../src/exfw/replay/case.py)按需启用 | 动态补充失败现场，复用调试截图，在下个动态用例采集前按需[恢复桌面](../src/exfw/models/dynamic/device/recovery.py) |
| 结果与报告 | 公共层提供路径、日志、执行状态、产物索引和扩展字段 | [动态结果处理器](../src/exfw/models/dynamic/result/processor.py)协调解析和平台上传。机型版本检查、指标、阈值、报告和历史数据修复留在动态模型 |

[BaseTestCase](../src/exfw/pytest_framework/base_case.py) 提供无设备上下文。三个设备模型都继承 [DeviceCase](../src/exfw/pytest_framework/device_case.py)，共用设备集合和步骤记录。等待器和弹窗处理器是 AW 能力，按实际需要由用例、业务 fixture 或模型持有。[GenericCase](../src/exfw/models/generic/base_case.py) 继续按需使用 AI，[DisplayCase](../src/exfw/models/display/base_case.py) 按用例管理主设备的显示配置，[DynamicCase](../src/exfw/models/dynamic/base_case.py) 按用例包装 `main`，为它提供 `self.page_waiter` 和 `self.popup_handler`，保留统计、Trace、专属步骤和失败取证。多床 runner 暂留动态模型，等第二个模型确有相同需求时再提取共用的进程管理。

## 3. 通用目录随执行范围变化

改造前，指定测试床后固定追加床名和轮次。现在[路径构建](../src/exfw/pytest_framework/core/artifacts.py)只添加需要的层级。通用单床直接写入任务目录，调度方传入 `--task-id` 并指定床时，按床分别写入。

### 3.1 普通会话直接按用例归档

`execution.output_dir` 默认是项目配置文件旁的 `outputs`。设置 `execution.name` 时沿用指定名称并防止覆盖。通用模型省略任务名时生成唯一任务目录，避免两次运行混入同一份日志。只收集不创建任务目录。

```text
outputs/百度功能测试/
├── execution.log
├── session_result.json
├── test_launch_<摘要>/
│   └── screenshot.png
└── test_search_<摘要>/
    └── search.log
```

同一床的主辅设备服务于同一次执行。床名、设备角色和序列号写入会话结果，单床默认不加设备目录或 `cases/`。若多个设备都要保存同类附件，可在该用例内部按角色区分。附件由实际写入方按需创建。

### 3.2 哪一层需要区分，就在哪一层加目录

下表路径相对于任务目录。测试床区分并行会话，round 包含整套用例，repeat 只归属于被重复的用例。

| 执行方式 | 用例产物相对路径 |
| --- | --- |
| 通用单床或无设备 | `<用例>/` |
| 单条用例重复 | `<用例>/repeat_001/` |
| 整套多轮 | `round_001/<用例>/` |
| 显式组合两种重复 | `round_001/<用例>/repeat_001/` |
| 多床全量运行 | `<床名>/<用例>/`，每床各有一份会话日志和结果 |
| 现有动态模型 | `<床名>/round_001/<用例>/`，单床也保留这两层 |

例如整套跑两轮，只有 B 每轮重复三次，顺序为 `A B B B C → A B B B C`。每轮 A、C 直接写入各自的用例目录，B 在同一用例目录下写入 `repeat_001/` 至 `repeat_003/`。每床应有 10 条执行记录。只在两个选项都明确启用时才组合，动态模型现有配置不引入 repeat。

### 3.3 目录只计算一次

沿用 [CaseArtifacts](../src/exfw/pytest_framework/core/artifacts.py) 和[现有 fixture](../src/exfw/pytest_framework/fixtures/artifacts.py)。执行入口确定会话根目录，调度方提供实际轮次和重复序号，公共函数拼接路径，模型自行决定目录内的文件。只需表达以下三个位置。

| 已有字段 | 目标含义 |
| --- | --- |
| `root_dir` | 本次 pytest 会话目录。通用单床就是任务目录，动态模型是任务下的床目录 |
| `run_dir` | 当前轮次的目录。没有轮次层时等于 `root_dir` |
| `case_dir` | 本次执行实际写入的位置。启用单例重复时已包含对应的 `repeat_NNN` |

用例、结果钩子、调试取证使用同一份路径信息，setup 提前失败时也能定位本次执行。[产物索引](../src/exfw/pytest_framework/hooks/case_results.py)沿用已有键，记录自定义截图和调试现场等附件的真实相对路径。目录整体移动后，报告仍能找到附件。无需给每个模型单独写目录管理器或开放路径模板配置。

## 4. 结果按一次实际执行记录

旧布局按轮号和用例 ID 合并。通用[结果存储](../src/exfw/pytest_framework/result/store.py)还区分本次执行的重复序号，避免先失败后成功时丢失第一条记录。动态模型继续使用原合并规则。

| 要区分什么 | 处理原则 |
| --- | --- |
| 哪个会话 | 同一批次共用 `task_id`，并行时再按床区分会话。直接启动的独立任务不能只凭目录名合并 |
| 哪条用例 | 保留用例名加短摘要。不同业务参数分别标识，只有明确的 repeat 序号从逻辑用例身份中分离。保留原始 nodeid，动态模型现有 ID 算法不变 |
| 哪次执行 | 在会话内按用例和实际启用的轮号、重复序号区分。一次执行的 setup、call、teardown 合成一条结果，不同执行分别保留，目录和记录一一对应 |

**通用结果**在  `session_result.json` 的 `cases[]` 逐条记录执行结果。只有实际启用时才记录 `round` 或 `repeat`。普通执行的日志、基类和结果都无需虚构“第 1 轮”。用例内部连续滑动三次仍是一条结果，动作次数按模型规则记录。失败重试另有语义，本次不引入重试调度。

**动态结果维持原状。** 继续输出当前的 `schema_version`、`artifact_layout`、`rounds[].cases[]`、动态扩展和解析文件。[执行 HTML](../src/exfw/models/dynamic/result/execution_html/loader.py)、[Excel](../src/exfw/models/dynamic/report/data/dataset.py) 和维护工具共用[批次与会话读取](../src/exfw/models/dynamic/result/reader.py)。不能为通用结果迁移而重写历史文件或改变现有统计口径。

通用会话写出版本 3 的 `case` 布局。[调试结果提取工具](../tools/hindsight/evidence.py)和[用例诊断脚本](../.agents/skills/generate-case/scripts/case_result.py)均可读取新旧格式。每个会话只写一份结果。

## 5. 隔离插件、设备和调度

### 5.1 插件注册与实际启用分开

新增模型优先复用 pytest 原生 fixture。模型通用能力放在基类，单组业务准备和恢复放在最近的 `conftest.py`，由需要的用例显式请求。只有新增命令行参数、收集钩子、整轮任务或会话级报告等需求才单独注册插件。顶层 `conftest.py` 负责声明插件，子目录直接定义 fixture。

1. 直接 pytest 与 runner 启动的 pytest 子进程使用同一组动态插件。动态插件在筛选后确定测试床要求、整套轮数和归档格式。动态基类通过 `dynamic_case_capture` 的依赖链触发设备准备、恢复和采集。仅注册动态插件不会启动采集、上传或改变选床。
2. [公共入口](../src/exfw/pytest_framework/plugin.py)创建会话目录、初始化结果并启动调度。只收集、没有选中用例或收集失败且未要求继续时，不分配目录。[会话结束钩子](../src/exfw/pytest_framework/hooks/session_results.py)只处理已初始化的结果。
3. [设备准备](../src/exfw/models/dynamic/dynamic_pytest/fixtures/device_info.py)、[恢复](../src/exfw/models/dynamic/dynamic_pytest/fixtures/recovery.py)和[采集](../src/exfw/models/dynamic/dynamic_pytest/fixtures/capture.py)限定在动态用例范围。报告及结束钩子也要检查适用范围。只选中通用或显示用例时，即使动态专用参数有误，也不触发动态配置校验、唤醒、恢复、采集、扩展写入或上传。
4. 允许从同一父目录收集并筛选。若最终选中的用例要求互相冲突的目录布局、设备准备或整套调度，在设备操作前说明冲突，分会话执行。暂不开发自动拆分调度器。

### 5.2 选床、主设备和调度各自有明确入口

- **通用选床**。复用[项目配置](../src/exfw/project_config.py)和[设备配置](../src/exfw/pytest_framework/core/config_loader.py)。无设备用例不连接。需要设备时单床自动选，多床直接 pytest 用 `--testbed` 指定一床。通用与显示模型优先取 `main` 或唯一设备，多机可显式按角色访问。
- **动态设备要求**。[动态项目配置](../src/exfw/models/dynamic/config.py)统一按角色查找 `main`，设备顺序不影响选择。[runner](../src/exfw/models/dynamic/runner/config.py) 检查每床的主机和跨床设备冲突，含辅助机。直接 pytest 只要求所选床有主机。[设备 fixture](../src/exfw/models/dynamic/dynamic_pytest/fixtures/device_info.py)提供主机驱动，动作、对时和两级采集都使用同一台设备。
- **轮次和重复**。保留动态入口的 `execution.rounds` 语义，公共插件不因共享 YAML 出现这个字段就接管普通会话。其他模型按需启用整套调度。[单例重复](../src/exfw/pytest_framework/fixtures/artifacts.py)复用 pytest 参数化，保留业务参数。原先依赖全局轮数的非动态任务应显式传入 `--exfw-rounds N`。
- **执行状态**。[调度器](../src/exfw/pytest_framework/rounds/scheduler.py#L22)会复用同一 item。[执行开始钩子](../src/exfw/pytest_framework/hooks/log_context.py)重置步骤和上一轮的时间偏移。[每例对时](../src/exfw/models/dynamic/dynamic_pytest/fixtures/time_sync.py)失败时使用电脑时间，保留已归档结果和跨轮设备连接。

## 6. 实施顺序和验收

每批只改对应范围。先用可重复的离线样例对照改造前后，再对涉及设备的改动做小范围真机回归。落实前两批后即可检查核心设计，无需同时重写采集、上传和报表。

| 顺序 | 工作 | 最小验收 |
| --- | --- | --- |
| 1. 固化动态行为 | 把基线样例随框架维护，独立于个人业务测试套 | 同一批原脚本覆盖直接 pytest、runner、调试和中断。比对用例顺序、动作统计字典、采集起止、相对路径清单和结果关键字段。时间戳、耗时等运行值允许自然变化 |
| 2. 确定目录和结果 | 复用已有路径函数，区分会话、逻辑用例和单次执行，先验证读写方 | 对照第 3 节六种布局。通用单床只记步骤时无空目录，附件路径在移动后有效。两次未命名任务互不覆盖。动态命名、未命名、调试三种路径符合第 1 节 |
| 3. 隔离插件和选床 | 验证父目录、单文件、`-k`、只收集及 runner 入口 | 混合目录只选通用或显示用例时与单独执行一致。无设备不连接。双床各自拿到完整 A、B、C，两轮各 6 次，批次共 12 次。中断数据可追溯到对应床 |
| 4. 按需调度 | 分开普通执行、整套多轮和单例重复 | 同一配置下普通用例执行一次。动态省略轮数、显式一轮和多轮分别符合第 1 节。重复执行先失败后成功仍保留两条结果。组合示例每床 10 条，普通业务参数不合并 |
| 5. 核对动态生命周期 | 仅在隔离需要时调整装配和结果交接 | 真机抽查现有脚本，动作和截图时机不变，失败现场在清理前获取，恢复不影响其他模型。Trace 记录保存后再释放。启用上传时，解析与 teardown 无论谁先结束都只入队一次，失败补传仍可用 |
| 6. 按证据优化 | 仅处理已复现的问题和实际瓶颈 | 用[离线采集测试](../tools/aw/test_dynamic_capture_modes.py)核对合并更新后的写入次数、Trace 释放顺序和最终文件内容。有轻量安装需求再拆[解析依赖](../pyproject.toml)。调整 [Excel 指标](../src/exfw/models/dynamic/report/sheets/summary.py)前后用历史数据核对数值及阈值 |

### 保留的独立问题

以下事项不作为本轮架构改造的前置条件，避免顺带改变动态行为。

- 选择部分测试床若有实际需求再增加入口，仍让每个入选床跑完整套用例。

**最终验收**可以用一个按用例重复采样的模型做检查。它应能直接复用选床、设备、步骤、产物和基础结果，只提供自己的采样、指标和清理逻辑。接入时无需修改公共插件或动态模型，也不会生成动态模型的轮次、动作统计或性能文件。

## 7. 第二轮改造与验收

| 顺序 | 改动 | 验收重点 |
| --- | --- | --- |
| 1. 固化基线 | 复用[双床回归](../tools/framework/test_dynamic_baseline.py)，追加同床双机和回放场景 | 原测试套每床 A、B、C 两轮。按床比对事件、动作统计、结果及路径。新增场景把辅助机排在 `main` 前 |
| 2. 设备继承 | `DynamicCase` 继承 `DeviceCase`，`self.devices` 与 pytest 的 `devices` 引用同一组原始驱动 | `self.device` 是本条用例独有的 `DynamicDevice`，辅助机点击不计入主机统计，弹窗点击仍计入 |
| 3. 动态装配 | 设备信息、恢复、回放和用例包装共用 `dynamic_main_device`。回放不依赖外部 `primary_device` | 原始连接跨轮复用，包装和计数逐条重建。保留局部 fixture 覆盖、设备唤醒范围及采集和清理顺序 |
| 4. 执行策略 | [动态插件](../src/exfw/models/dynamic/dynamic_pytest/plugin.py)决定 YAML 轮数、repeat 限制和按床归档。[公共插件](../src/exfw/pytest_framework/plugin.py)负责选床、目录创建和调度 | 结果格式只影响结果读写。动态省略轮数和显式一轮均有 `round_001`，开启采集时均有轮级任务。普通用例可按需组合轮次和 repeat |
| 5. 脚本入口 | [模型指南](../src/exfw/models/dynamic/GUIDE.md)、API 查询、[预检](../src/exfw/mcp/case_preflight.py)和两端 Skill 统一主辅机写法 | 新脚本用 `self.devices["角色名"]` 访问辅助机。已有 `devices["角色名"]` 有效。可静态识别的原始主机调用按模型替换规则提示修正 |

本轮保留显示模型的业务逻辑、全床设备连接和唤醒方式。性能采集目标仍为 `main`。离线回归覆盖模拟设备和本地结果，真机截图时机、正式上传与补传、异常中断后的平台汇总仍需在相应环境确认。

## 8. 执行可靠性与结果处理

- [AW](../src/exfw/aw/trace/collector.py) 核实采集进程和产物状态，各模型决定采集范围。动态模型按用例保存失败记录，确认写入后才释放本次记录。见[异常回归](../tools/aw/test_dynamic_trace_results.py)。
- [轮次调度](../src/exfw/pytest_framework/rounds/scheduler.py) 隔离实例与报告数据，保留 session 级资源。项目使用 pytest 原生 importlib 导入，允许测试套之间存在同名文件。
- [启动校验](../tools/framework/test_config_validation.py) 覆盖重复配置、设备角色、驱动和动态配置。配置错误应在读取主机版本、创建任务目录之前暴露。
- [结果存储](../src/exfw/pytest_framework/result/store.py) 统一使用 `SessionResult` 和 `CaseResult`，按执行标识查找记录，增量更新统计。写出时保留通用 v3 和动态 v2 两种布局。扩展字段默认在内存合并，每次保存仍原子替换完整 JSON。动态处理器从轮次和用例的清单汇总采集异常条数，解析和上传仍分别统计状态。
- [报告回归](../tools/framework/test_report_scope.py) 覆盖批次清单、历史目录移动、手工合并和同批多床取数。批次只纳入清单中的会话，无清单时保留手工合并。

### 动态会话的本地写入次数

下表按单个测试床、关闭上传、各阶段正常完成计算。N 为所有轮次中实际执行的用例总数，R 为轮数。runner 的 `task_result.json` 继续保存批次清单，用例详情保留在各床会话中。

| 生效配置 | `session_result.json` | `parsed_results.json` |
| --- | --- | --- |
| 关闭采集 | 4 + N | 不创建 |
| 采集开启，解析关闭 | 4 + 2N + R | 不创建 |
| 采集、解析均开启 | 4 + 2N + R | 1 + N + R |

会话初始化、登记动态运行信息、保存退出状态和保存处理汇总各写一次。每条用例在 teardown 保存最终结果。启用采集时，每条用例在释放 Trace 前还会保存一次动作统计、失败现场、采集清单及解析和上传初始状态，每轮结束时另存一次轮级清单。解析文件初始化后逐条保存用例和轮级明细，解析状态随会话的下一次写入或收尾保存。进程中断时，已保存的明细可能比会话状态更新。读取会话时保留原始状态，只有需要性能指标的报告才加载解析明细。

[动态会话收尾](../src/exfw/models/dynamic/dynamic_pytest/plugin.py)先排空后台任务，再由通用框架保存退出状态。若保存失败，保留原始异常并释放资源，跳过设备上传收尾和后续处理汇总写入。见[结果处理回归](../tools/framework/test_dynamic_result_processor.py)。

例如，单轮 42 条用例全部采集并解析时，会话文件由 174 次写入降至 89 次，解析文件仍写入 44 次。[采集开关回归](../tools/aw/test_dynamic_capture_modes.py)检查实际原子写入顺序和内容，[多床回归](../tools/framework/test_dynamic_baseline.py)按床核对多用例、多轮的写入次数。

## 9. 动态模型内部分工

CLO 与 PNM 保持独立测试套。两套中的同名方法可以有不同的操作和 Trace 范围。runner 预检批次配置，为每个测试床启动独立的 pytest 进程执行完整测试套，再汇总结果。采集、解析和用例上传服务在各床的 pytest 会话中创建。每床的[采集服务](../src/exfw/models/dynamic/capture/README.md)绑定本床主设备 SN，首轮日志先于首例的设备驱动初始化。驱动仍由会话 fixture 连接并跨轮复用。

| 环节 | 职责及故障边界 | 离线验证 |
| --- | --- | --- |
| [配置](../src/exfw/models/dynamic/config.py)与[运行时](../src/exfw/models/dynamic/dynamic_pytest/runtime.py) | 按生效开关调用采集、解析和上传模块各自的校验入口。runner 只做预检，pytest 运行时复用本进程校验结果装配服务，执行阶段直接使用实例 | [启动校验](../tools/framework/test_config_validation.py) |
| [设备动作](../src/exfw/models/dynamic/device/)与[用例上下文](../src/exfw/models/dynamic/dynamic_pytest/fixtures/case_context.py) | 每次执行独立保存主机动作快照，关闭采集或上传仍保留统计 | [动作与等待器](../tools/aw/test_page_context.py) |
| [进度显示](../src/exfw/models/dynamic/runner/terminal.py) | 进度文件或终端异常只影响显示，核对退出码、批次、测试床、主机及会话执行记录，防止只收集却误判完成 | [进度异常](../tools/framework/test_runner_progress.py) |
| [采集](../src/exfw/models/dynamic/capture/service.py)和[解析](../src/exfw/models/dynamic/analyse/service.py) | 轮次与用例共用 `capture.logs`、`capture.traces` 和 `capture.errors`。清单保存成功后确认释放 Trace 记录。日志按采集项名称选择指标并保留阶段，Trace 按文件名匹配。解析状态与用例成败独立 | [采集异常](../tools/aw/test_dynamic_trace_results.py)、[解析与报告对比](dynamic-performance-review.md#51-采集清单与指标缺测处理已完成) |
| [结果](../src/exfw/models/dynamic/result/processor.py)和[上传](../src/exfw/models/dynamic/upload/coordinator.py) | 解析结果原子写入成功后发布内存快照。只有开启上传才创建协调器，收到解析结束和用例最终状态后发送，轮级日志独立提交 | [结果与补传](../tools/framework/test_dynamic_result_processor.py) |
| [离线读取](../src/exfw/models/dynamic/result/reader.py) | 按清单校验批次和主机，支持旧目录迁移。HTML 保留中断设备并展示轮次解析状态。历史重解析按床另存完整的轮级和用例明细，可单独选择用于出表 | [历史数据](../tools/framework/test_dynamic_reader.py)、[重解析与出表](../tools/framework/test_dynamic_reparse.py) |
| [动态截图](../src/exfw/models/dynamic/base_case.py) | 新截图用 JPEG 质量 85，文件名以 `.jpg` 结尾。历史附件沿用记录的路径。目录创建、截图和编码失败均不打断用例 | [采集回归](../tools/aw/test_dynamic_trace_results.py) |
| [报告](../src/exfw/models/dynamic/report/report_generate.py) | 先计算指标并收集汇总，再绘制明细。单页失败保留汇总，保存成功后才归档卡顿 Trace | [工作簿异常](../tools/framework/test_report_render.py) |
