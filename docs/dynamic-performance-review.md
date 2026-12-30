# 动态模型性能数据全流程评审

范围覆盖本地 runner、pytest、动态采集与 AW、内置解析引擎、结果存储、执行报告、性能 Excel 和 BD 卡顿 Trace 归档。上传平台、显示模型、调整业务阈值和改变正式用例均不在本次评审范围内。解析迁移、调度精简、采集清单交接和默认指标缺测处理已完成。报告已按执行范围、指标计算和 Excel 展示划分职责，默认在一次批次执行完成后出表。

## 1. 结论

现有按测试床、轮次、用例、操作分配工作的方式适合动态模型。保留每床一个 pytest 进程、用例同步采集、后台解析、批次结束后出报告的顺序。数据在模块间交接时要保留以下信息。

| 需要保留的信息 | 当前处理 | 影响 |
| --- | --- | --- |
| 哪些文件属于本次执行且可用 | 按清单路径读取文件，日志使用采集项名称和阶段，Trace 使用文件名和场景 | 避免误读目录残件，保留多节点日志中的有效部分 |
| 哪些用例和动作属于本次报告 | 页首用例数和通过率按所选轮次统计，动作从解析行回查 | 缺少解析行的已结束用例仍计入执行概况，其动作不进入性能统计 |
| 哪些指标确实测到了 | 按字段保留有效数值，缺测不填 0，雷达按各项成功解析的时长汇总 | 单个指标能区分缺测和零事件，部分用例缺少观测时仍需核对动作覆盖范围 |

重出报告继续使用同一批次的执行记录和解析明细。更换解析逻辑时先重新解析，再生成 Excel。

## 2. 迁移和验证证据

- 解析源码来自另一台电脑的 `models/dynamic/analyse/engine`，迁入时共 82 个 Python 文件、4 个 JSON、3 个 YAML、3 份说明和 1 个 Windows Perfetto 程序。配置和程序与原 2.0.8 包逐字节一致。统一结果类型、损坏 JSON 处理、必要 SQL 错误传播和初始化失败时的进程回收来自迁入版本。原先没有注册实现的 `click_response` 不在当前配置中，应用内点击仍用 `click_transition`。
- 保留本工程的启动前 Pydantic 校验、按开关装配、有效 Trace 过滤及场景回填。运行与离线重解析共用 [指标映射](../src/exfw/models/dynamic/analyse/profile.yaml)。未套用另一台电脑的旧调度器和结果模块。
- 用两套引擎分别读取 31 份匹配当前配置的历史文件，含 8 份 Trace、23 份日志。逐份比较适配器输出，28 份成功、3 份失败，两边结果一致。失败的是 1 份 IOMeasure 和 2 份 IOStat，原文包含节点不存在或读取权限不足。此项按文件直接解析，和自动运行时按清单筛选的文件数不同。
- 移除独立解析包后，构建并解开框架 wheel，核对 93 个引擎文件。对两份各含一轮一个用例的历史会话，在临时目录用包内引擎重算轮次和用例结果，经过 `ParsedResultStore`、本地读入、指标计算和工作簿保存，再用 openpyxl 读取。两次均生成 17 张表，与从各自原有解析明细生成的工作簿逐表比较，单元格值一致。此验证不代表所有原有公式正确。
- 历史百度用例失败前记录了 6 次普通滑动。执行日志证实点击异常后按 `delete_on_error=True` 删除了当前 `AppClick1`，其他 3 份 Trace 均保留。2 条滑动未配置解析，最终有 1 份启动解析结果。通过用例有 9 次普通滑动，解析了启动、点击和退出。两例均有 3 份轮级、6 份用例级日志进入解析。两份样本都未命中 BD 归档，不能据此验证卡顿时的文件复制。
- CLO 38 个、PNM 42 个正式用例的收集标识和源码散列与迁移前一致。未连接手机，未执行设备侧命令。下文分别注明历史数据、离线构造样例和静态路径推断。多床、多轮和异常退出不具备本次完整真机样本。

## 3. 一条数据经过哪些任务

| 时间与归属 | 调度入口 | 输入、执行和交付 |
| --- | --- | --- |
| 批次 | [runner/main.py](../src/exfw/models/dynamic/runner/main.py) | 每个测试床启动独立 pytest，同一批用例在每床完整执行。记录 `task_result.json`，正常结束和用例通过率分别判定 |
| 每床会话 | [config.py](../src/exfw/models/dynamic/config.py)、[runtime.py](../src/exfw/models/dynamic/dynamic_pytest/runtime.py) | 采集服务按本床主设备 SN 绑定 [AdbCommands](../src/exfw/aw/device/android/adb.py)，跨轮复用。启用采集且启用解析时才校验解析映射、创建解析池与明细存储。停采时保留动作和执行结果 |
| 每轮 | [round_capture.py](../src/exfw/models/dynamic/dynamic_pytest/round/round_capture.py) | 按配置清理并启动持续日志。首轮先启动日志，再由首例连接 UI 驱动。轮末取 dumpsys meminfo，逆序停采，以轮为单位提交一次解析 |
| 每例 | [capture fixture](../src/exfw/models/dynamic/dynamic_pytest/fixtures/capture.py)、[采集服务](../src/exfw/models/dynamic/capture/service.py) | 开始前恢复 Trace、清理旧文件、取 IOStat 和内存起点、重置雷达，最后重置 IOMeasure。结束时取 IOMeasure、IOStat、雷达和内存终点，拉回 Trace。即使业务断言失败也走收尾 |
| 每次操作 | [动态 Trace 包装](../src/exfw/models/dynamic/capture/trace.py)、[AW Trace](../src/exfw/aw/trace/collector.py) | 用例决定窗口、名称和描述。动态层补前缀，AW 负责同一设备的启停和记录。动作数另由 [action_stats.py](../src/exfw/models/dynamic/device/action_stats.py) 记录，不能从 Trace 数量推算 |
| 采集与解析交接 | [结果处理器](../src/exfw/models/dynamic/result/processor.py) | 先将动作、现场和采集清单写到 `session_result.json`，成功后确认本次 Trace 记录，再发后台任务。关闭解析仍保留执行信息 |
| 单文件解析 | [分析服务](../src/exfw/models/dynamic/analyse/service.py)、[内置引擎](../src/exfw/models/dynamic/analyse/engine/README.md) | 用例或轮级任务先等日志，再处理 Trace。日志一文件一次打开，多个指标分别运行。Trace 按文件和指标组合打开 Perfetto。明细提交到 [parsed_results.json](../src/exfw/models/dynamic/result/parsed_store.py)，阶段状态回写会话 |
| 汇总与展示 | [会话收尾](../src/exfw/models/dynamic/dynamic_pytest/plugin.py)、[数据集](../src/exfw/models/dynamic/report/data/dataset.py)、[报告入口](../src/exfw/models/dynamic/report/report_generate.py) | 先等后台任务，再完成会话。批次读取各床结果，执行 HTML 使用执行事实，性能 Excel 组合执行信息和解析明细。保存 Excel 后选择并复制 BD Trace |

保留“正常跑完即完成”的定义。测试床执行状态、用例结果、采集是否完整、各指标是否有效是四个独立问题。报告出现缺测应当可见，同时保留正常执行状态和已取得的数据。

## 4. 当前默认配置的实际去向

| 产物 | 解析与报告去向 | 判断 |
| --- | --- | --- |
| AppLaunch、AppClick | 启动、点击的响应与耗时，进入汇总和明细 | 正常使用 |
| CameraPhoto | 按相机来源解析启动，有响应时间的记录转成点击数据 | 仅有启动耗时时不进入拍照响应统计 |
| AppExit | 解析 `exit_animation`，目前 Excel 未直接绘制该指标。启退卡顿来自雷达 | 先确认是否有离线消费者，不能据此删除退出 Trace |
| AppSwipe | 默认不解析其 Trace，滑动卡顿来自雷达，滑动次数来自设备包装，滑动 Trace 可用于卡顿归档 | 这是三种不同数据。不要仅因存在滑动解析器就默认开启 |
| 控制中心、负一屏等 | 有正式采集点，当前未映射到 Trace 指标，部分场景有雷达统计 | 区分诊断留档和自动计算，按需要确定保留成本 |
| JankRaw、AdbLog、DumpsysMeminfo | 轮级日志进入内存、Jank 和自启清理等统计 | 同一轮只消费一次，不能按用例重复累计 |
| EventsLog、DmesgLog | 默认采集留档。EventsLog 在 [profile.yaml](../src/exfw/models/dynamic/analyse/profile.yaml) 中将 `events_log: []` 改成 `events_log: [parse_events_log]` 即可接入解析与报告 | 无事件时解析返回空列表。DmesgLog 继续用于诊断 |
| actionstats | 同一文件产生 animation、fling、fluency fling 三项。当前卡顿统计和归档主要用 animation、fluency fling | 三个指标不能相加。成功但没有事件的样本仍有观测时间 |
| IOStat、proc_memory、IOMeasure | 起止快照或窗口数据进入内存和 IO 表 | 按字段区分快照值、累计计数和区间值 |

依据为 [采集映射](../src/exfw/models/dynamic/capture/profile.yaml)、[解析映射](../src/exfw/models/dynamic/analyse/profile.yaml)、[指标路由](../src/exfw/models/dynamic/report/data/transform.py) 和 [BD 选择](../src/exfw/models/dynamic/report/bd_jank/selection.py)。两套正式用例静态扫描有 116 处 AppSwipe、82 处 AppExit 采集调用，循环和条件会改变实际执行次数。调整默认采集前应先确认这些文件的诊断用途。

## 5. 优先处理的确定问题

### 5.1 采集清单与指标缺测处理（已完成）

旧版采集曾将只有权限错误的 IOStat 文件记作成功。另一组历史样本中，两个 IOMeasure 文件都缺少 FS 节点，但仍有 Block 和 SCSI 数据。这两种情况需要分别处理。

- [持续日志](../src/exfw/models/dynamic/capture/logs/continuous.py)由动态模型管理进程，区分提前退出与主动停止。正常采集期间可以没有目标事件。
- [快照](../src/exfw/models/dynamic/capture/logs/snapshot.py)每组节点只执行一次批量读取。部分失败时，能分离错误信息就保留有效数据，无法分离时将该快照记为失败。[雷达](../src/exfw/models/dynamic/capture/logs/radar.py)要求本例重置成功后才导出。
- [Trace 采集](../src/exfw/models/dynamic/capture/trace.py)将可用文件交给解析配置匹配。意外缺失记入错误，主动丢弃的 Trace 仅保留时间信息供报告关联。
- 轮次和用例都在 `extensions.dynamic_model.capture` 中记录 `logs`、`traces` 和 `errors`。正式解析直接接收文件列表。离线重解析和卡顿归档遵循同一清单，显式空列表跳过，仅历史结果缺少对应清单时按目录查找。见[采集模块说明](../src/exfw/models/dynamic/capture/README.md)。

日志按清单中的 `name` 选择指标，`stage` 随解析结果进入报告。旧轮次日志按停止或导出记录读取，避免重复处理同一文件。空结果、缺失值和解析失败按[解析结果约定](../src/exfw/models/dynamic/analyse/engine/README.md#解析结果约定)处理。点击触控匹配、WMShell 修正、退出帧间隔筛选、动作计数和指标公式均保持原有逻辑。

**本轮历史数据对比**用改动前后的源码分别解析相同文件，结果写入独立目录。两次百度会话各有一个用例，一次通过、一次失败。18 份日志和 4 份已映射 Trace 均成功。四份 Trace 明细完全一致。日志补齐 14 个采集阶段，两份 IOMeasure 的 FS 节点均不可读，各 10 个字段由 0 改为 `null`，Block 和 SCSI 计数不变。

两份 Excel 各 17 张表。工作表名称和顺序、合并区域、列宽、样式和数字格式不变。共检查 2459 个非空单元格，其中 2419 个值相同。其余 40 个只涉及缺测显示。

| 变化位置 | 单元格数 | 对比结果 |
| --- | ---: | --- |
| IOMeasure 明细 | 20 | 两份缺失 FS 层的计数从 0 改为 `-` |
| 汇总页 FS 读取比例 | 4 | 缺失分子和分母时显示 `-` |
| 汇总页冷、温、热分组 | 16 | 缺少样本的均值、标准差改为 `-`，例如 `0/30.0/0` 改为 `-/30.0/-`，有观测的零标准差保留 |

另外直接对比了 6 份 Trace 和 10 份日志。6 份 Trace、4 份内存快照的结果一致。6 份只有节点读取错误的旧 IO 文件仍判失败，错误说明更具体。以上均为本地回放，设备侧采集命令仍待真机核实。

### 5.2 报告范围和动作口径

[执行统计](../src/exfw/models/dynamic/report/data/execution.py)在整场出表时沿用会话摘要。选择单轮时，仅统计该轮已有执行结论的用例。用例缺少起止时间或性能明细也能计入执行概况。总测试时间继续取所选设备中最长的会话时长，单轮出表也沿用这一字段。

[本地数据源](../src/exfw/models/dynamic/report/data/local.py)用 `local_run_id` 核对解析文件，在同一轮次按 `case_id` 关联并校验 `nodeid`。有匹配解析行的用例计入动作统计，包含执行失败前已经记录的动作。没有解析行就不补动作。

| 第 1 轮通过且滑动 2 次，第 2 轮失败且滑动 4 次 | 用例数 | 通过率 | 计入报告的滑动 |
| --- | ---: | ---: | ---: |
| 只选第 1 轮 | 1 | 100% | 2 |
| 只选第 2 轮，有解析行 | 1 | 0% | 4 |
| 全部轮次，两轮都有解析行 | 2 | 50% | 6 |
| 全部轮次，第 2 轮缺解析行 | 2 | 50% | 2 |

动效和滑动仍分别累计各自成功解析的观测时间。部分用例缺雷达观测时，分子只包含已知卡顿，动作分母仍采用上述规则。现有数据按用例关联，无法由此判断每一次动作是否有雷达观测。

### 5.3 非空 Jank 数据导致内存和 IO 表缺失（已修复）

[引擎](../src/exfw/models/dynamic/analyse/engine/log/parsers/logcat/jank_log.py)保留 JLOG413 整数耗时列表，[报表汇总](../src/exfw/models/dynamic/report/metrics/log/jank_log.py)仅在拼接展示文本时转为字符串。两份历史用例没有此类事件，另用[含整数耗时的样例](../tools/framework/test_log_report_missing.py)验证内存、IO 与 Jank 数据可以一起计算。

### 5.4 多床汇总的事件归属

[AdbLog 解析器](../src/exfw/models/dynamic/analyse/engine/log/parsers/logcat/adb_log.py)已在每份轮级日志内提取进程事件并关联 iAware 请求。同一进程沿用严格早于启动、最早未用请求优先的口径。冷、热启动次数仍统计全部允许的请求。[自启清理统计](../src/exfw/models/dynamic/report/metrics/log/adb_log.py)逐文件判断高频段，再汇总次数。不同测试床或轮次的同名进程不会相互借用请求或拼成高频段。

[EventsLog](../src/exfw/models/dynamic/report/metrics/log/events_log.py)按来源会话、主设备和轮次关联执行窗口。匹配到启动和点击场景的样本分别进入对应的日志统计，其余事件保留明细与分组。两份历史日志启用后识别出 62、65 ms 的百度启动和 75 ms 的搜索页跳转。历史 AdbLog 缺少匹配事件，跨床和跨轮次场景用[构造样本](../tools/framework/test_dynamic_adb_events.py)验证。

[Trace 场景查找](../src/exfw/models/dynamic/report/metrics/trace/context.py) 优先用已保存的场景，回退时靠序列号、轮次、用例名和文件名。[BD 归档](../src/exfw/models/dynamic/report/bd_jank/archive.py) 先按序列号分配，后按轮次、用例和可选的 case_id 查找。手工合并同一手机的两次运行时仍可串到另一场会话。CLO 和 PNM 静态扫描有 36 个同名测试方法，不能把名称当成唯一身份。保留来源会话直到归档完成。单轮重出目前按设计整目录重建 `bd_jank`，是否保留其他轮的旧归档属于产品选择，暂不改变。

### 5.5 指标与 Excel 的交接

- [启动](../src/exfw/models/dynamic/report/metrics/trace/startup.py)和[点击](../src/exfw/models/dynamic/report/metrics/trace/click.py)共用[分组统计](../src/exfw/models/dynamic/report/metrics/trace/groups.py)。第 0 页与第 2 页的响应延迟分档采用 `[155,245)`、`[245,390)`、`[390,+∞)` 毫秒。第 0 页的响应、耗时与类型比例统计冷、温、热三类。明细、全部类型分组和线程状态保留类型未知的有效数据。
- [公共统计](../src/exfw/models/dynamic/report/metrics/statistics.py)保留原有标准差定义。第 0 页使用总体标准差，Trace 和 EventsLog 的分组表使用样本标准差。只有一个样本时均为 0。历史启动响应 30、29 ms 的两种标准差分别为 0.50、0.71 ms。
- [线程状态](../src/exfw/models/dynamic/report/metrics/trace/thread_states.py)原始值为纳秒，逐列提取有效样本，转换成毫秒后统计。明细保留浮点值并显示两位小数，分组计数仍为整数。第 0 页的均值和标准差保留两位小数。
- Excel 缺少数据字段或值为 `None` 时显示 `-`。内存、IO 明细中的数字计数写为数值。第 15 页的 iAware 标题对应允许拉起请求总次数。自启或清理总数为 0 时保留实际次数，占比显示 `-`。

- [启动解析](../src/exfw/models/dynamic/analyse/engine/trace/parsers/startup/transition.py)已将启动响应和耗时分开保留。[报告回归](../tools/framework/test_report_render.py)覆盖历史耗时 `[-1, 510, 600]`，均值为 555 ms，真实响应时间 0 仍计入样本。
- [雷达统计](../src/exfw/models/dynamic/report/metrics/log/radar.py)已按动效和滑动各自的成功观测累计时长。分档仍以第一条 Marks 当列名，再按下标相加。构造不同分档的两份数据可造成错列或漏掉末档。当前历史样本不足以证明真实混用有多频繁，后续需核对 Marks 与 Counts。
- [报表入口](../src/exfw/models/dynamic/report/report_generate.py) 目前按路由字典是否非空决定自动出表。仅含 `exit_animation` 时也会通过检查，现有工作表却不消费它。应按实际可展示的指标判断，并列出缺测或计算失败的部分。

## 6. 需要确认业务语义或真机条件的事项

| 项目 | 已观察到的行为 | 建议和验证边界 |
| --- | --- | --- |
| 内存累计值 | [内存模块](../src/exfw/models/dynamic/report/metrics/log/memory.py) 收集起止两份快照，汇总时 对 kswapd 直接求和。真实样本一对值 16,247 和 16,247 显示为 32,494，另一对 16,264 和 16,268 显示为 32,532 | 如果要报告测试期间发生次数，两组分别应是 0 和 4。先明确“快照累加”还是“窗口增量”，同时处理计数器重置、单侧缺失和多床。MemAvailable 等瞬时值仍可取快照统计 |
| IOStat 时间范围 | [io_stat.py](../src/exfw/models/dynamic/report/metrics/log/io_stat.py) 按 SN 取最早与最晚快照作差。只有一个时间点时仅保留明细，跨轮仍包含空档 | 明确整床时间还是各例执行时间。同 SN 跨会话不能直接相减 |
| Trace 解析范围 | [动态模型](../src/exfw/models/dynamic/capture/trace.py)沿用原有文件命名，[解析器](../src/exfw/models/dynamic/analyse/trace_analysis.py)按文件名匹配配置 | 仅排除明确采集失败、主动丢弃、缺失或空文件。采集阶段不根据时长推断内部数据是否完整 |
| 设备环境和清理 | [AW 环境准备](../src/exfw/aw/trace/utils.py) 尝试改变持久属性、SELinux 状态和 IPC 跟踪，异常被忽略。[采集器](../src/exfw/aw/trace/collector.py) 有每例恢复和重试，未见覆盖全部设备状态的对称还原 | 真机长跑前优先核实各命令是否必要，按设备会话记录原值，只恢复本次确实改变的状态，末例异常后对本次持有的资源做最后清理。本次未执行这些命令，不能判断目标设备实际生效情况 |
| 配置和分派 | [profile.py](../src/exfw/models/dynamic/analyse/profile.py) 启动前检查指标名，按 [TraceParser](../src/exfw/models/dynamic/analyse/engine/trace/trace_parser.py) 方法签名校验多余和缺少的必填参数 | 已完成。运行时直接传参，具体业务取值由分析器判断 |

## 7. 模块划分与运行任务的取舍

### 保留职责，收紧交接

| 层 | 保留 | 建议调整 |
| --- | --- | --- |
| 通用 pytest / AW | 设备连接、命令执行、文件传输、Trace 启停、基础结果和写盘能力 | AW 提供设备命令和 Perfetto 管理，持续日志进程、雷达窗口和统计口径留给动态模型 |
| 动态插件与 capture | 插件安排执行时机，采集服务按配置调度日志和 Trace | 轮级停止和用例收尾都返回文件及异常清单。用例级先保存清单再确认 AW 记录 |
| analyse 与 engine | [服务](../src/exfw/models/dynamic/analyse/service.py) 统一调度。日志和 Trace 模块分别匹配文件、调用解析器、组装明细 | 引擎保留独立的日志与 Trace 上下文，公开方法直调分析器，共用结果类型。引擎无需知道 pytest、用例状态和报告列名 |
| result | `session_result.json` 为每床执行事实，`parsed_results.json` 为独立明细，`task_result.json` 为批次入口 | [处理器](../src/exfw/models/dynamic/result/processor.py) 已把写盘和上传委托给专门对象，适合保留为协调者。避免它再判断文件有效性或解释业务指标。无需引入数据库或每例单独一份结果 |
| report/data | 读取数据、选择执行范围、组装报告数据集 | [dataset](../src/exfw/models/dynamic/report/data/dataset.py) 统一定义与构建数据集，[local](../src/exfw/models/dynamic/report/data/local.py) 和 [remote](../src/exfw/models/dynamic/report/data/remote.py) 分别读取本地与服务端明细，[execution](../src/exfw/models/dynamic/report/data/execution.py) 一次遍历会话内的用例生成统计与时间线，[transform](../src/exfw/models/dynamic/report/data/transform.py) 负责展开和路由 |
| report/metrics 与 sheets | 指标计算和 Excel 排版分开 | 同一业务的计算与工作表使用相同相对路径。EventsLog 的场景匹配位于日志指标模块。内存、IOMeasure、IOStat 分别计算和出表，按原顺序输出第 10 至 14 页 |
| runner 和 report | 汇总进程状态，执行 HTML、性能报告、BD 归档各自完成 | 报表只消费已落盘数据。HTML 在设备概览展示轮级解析状态。BD 归档失败按床告警，其他床继续归档，保留已保存的 Excel |
| [整批重解析](../src/exfw/models/dynamic/tools/README.md) | 复用当前解析配置、采集清单和标准结果文件格式 | 每床一次写出独立 JSON，沿用原会话标识、轮次与用例身份。用指定文件生成对照报告时，保留原有 BD 归档。原执行记录不回写 |

### 当前任务粒度和成本

- 每床有一个外层任务池，默认 2 个线程协调轮次或用例；一个文件级池，默认 8 个线程。外层会等待内层，直接合并进同一阻塞池存在相互等待风险。保留两层，先观察多床的解析积压、峰值内存和收尾等待。
- [Trace 匹配](../src/exfw/models/dynamic/analyse/trace_analysis.py) 以 `(文件, 指标)` 分派，每个组合启动一次 Perfetto。当前每个匹配场景仅一个指标，未证明存在重复加载成本。将来同一文件配置多个指标时，再改为单文件只打开一次，指标分别报告成功与失败。
- 解析明细目前持锁更新整份 JSON。保留原子写和失败隔离。只有在实际大批次证明写盘是瓶颈后再优化，避免增加中断恢复协议。暂不引入额外服务、队列或常驻解析进程。
- 新增指标只需实现分析器并通过对应解析器的公开方法调用。按需加入 [profile.yaml](../src/exfw/models/dynamic/analyse/profile.yaml) 和报告。保留未默认启用的可调用指标，不需要另外维护注册表。
- [全局汇总](../src/exfw/models/dynamic/report/metrics/summary.py)负责按既有顺序组合第 0 页。具体计算在各自业务模块，通用表头、合并和数字格式由 [Excel 写入器](../src/exfw/models/dynamic/report/utils/excel_generator.py)负责。清理了旧 JSONL 读取、固定任务调试脚本、重复的动作中转字段和样例代码。保留未启用业务的实现。
- 明细、结果汇总和自启清理页共用单页创建与失败清理。工作表由 openpyxl 工作簿直接管理。业务模块指定左对齐列和小数列，自动列宽最多为 80。见[绘制回归](../tools/framework/test_report_render.py)。
- [启退动效](../src/exfw/models/dynamic/report/metrics/trace/animator.py)和[输入法](../src/exfw/models/dynamic/report/metrics/trace/keyboard.py)各自负责汇总，共用[帧统计](../src/exfw/models/dynamic/report/metrics/trace/frames.py)。滑动、其他动效和按键卡顿仍可独立绘制。上述可选工作表均未接入默认 Excel。
- 目录整理前后用两份历史解析数据各出默认与启用 EventsLog 的报告，4 份对照中所有 `xl/` 文件内容一致。另用有数据和空数据两种输入比对 10 张未启用工作表，工作表和样式内容一致。

### 源码迁移后暴露的维护成本

本轮精简后，构建并解包 wheel 核对了 75 个引擎文件。用精简前后的服务分别重算上述两份历史会话，保存的解析 JSON 一致。每份 Excel 的 17 张表顺序一致，工作簿内 `xl/` 的 21 个文件逐字节相同，包含单元格和样式。另对照 31 份历史文件，28 份成功、3 份 IO 失败，仅失败项的 `error` 增加了具体指标和原因。[解析回归](../tools/framework/test_dynamic_analysis_engine.py) 覆盖零事件、坏数据、必要 SQL、序列化和进程关闭异常。[配置和服务回归](../tools/framework/test_dynamic_profiles.py) 覆盖启动前参数绑定、部分失败、任务提交失败和结果排序。

迁入时 Pyright 在引擎中报告 337 个错误、9 个警告。精简后默认配置的启动、点击和退出解析路径已通过类型检查。动态模型及相关回归测试还剩 159 个类型错误，集中在未默认启用的滑动和键盘弹出实现。检查结果不等同于算法缺陷数量。

## 8. 后续按批次实施和验收

| 顺序 | 一批只处理一个目标 | 最小验收 |
| --- | --- | --- |
| 1 | 报告回归（已完成） | 两份历史解析结果分别按默认配置和启用 EventsLog 出表。工作表名称、顺序、行列数和合并区域保持一致。另验证单轮筛选、字段缺测和响应边界 |
| 2 | 真机核对采集命令 | 持续命令提前退出、雷达重置失败、IO 部分节点无权限。真机长跑前核实设备环境准备与恢复 |
| 3 | 保留既有业务口径 | 保持动效分档、内存累计、重复启动和清理统计。当前流程只对单批次出表，同一 SN 跨批次合并与混合雷达分档暂不扩展 |
| 4 | 按实际收益收拢代码 | 默认解析路径的类型修正和无引用引擎代码清理已完成。多床实测后再考虑资源上限、调度和写盘优化 |

各批次保持正式用例、主设备动作统计、每床全套执行、原有输出目录和任务完成判定不变。报告修正应列清哪些指标预期改变、变化原因和前后样例，不能把“工作簿成功生成”作为唯一验收条件。
