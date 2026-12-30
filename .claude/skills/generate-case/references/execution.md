# 检查、回放与调试产物

## 仅检查收集

生成阶段只做静态检查和 pytest 收集，不运行测试。全新工作区先确认项目虚拟环境与测试套插件可用。以下命令在 EXFW 工程根目录使用，按实际用例替换路径。自定义配置可传 `--project-config PATH`。

```powershell
uv run python -m exfw.mcp.case_preflight tests/display/test_example.py --pytest --collect-only -q
```

记录收集到的完整 nodeid（含参数化编号）。仅生成或检查收集的任务到此停止。

## 授权后回放

确认已获准运行指定用例。核对上级 `conftest.py` 的插件配置、测试床、设备、前置状态、采集和上传配置。需要时在目标模型目录核对配置。按需核对[生成交接](#生成后立即回放)与[负载缩减](#测试负载缩减)，释放本次全部 MCP 连接。

本次新写或修改的脚本统一从下列入口回放。每次只传一个目标，`--pytest` 后接 pytest 选项。预检失败时停止，按当前模型查询签名和替代入口。仅调试已有用例时沿用原来的 `uv run python -m pytest "<完整 nodeid>"` 和相同的 pytest 选项。

```powershell
# 默认执行一遍
uv run python -m exfw.mcp.case_preflight "<完整 nodeid>" --pytest -p exfw.debug.plugin --testbed NAME
# 跨轮复现，例如调试三轮
uv run python -m exfw.mcp.case_preflight "<完整 nodeid>" --pytest -p exfw.debug.plugin --exfw-rounds 3 --testbed NAME
```

调试保留 `-p exfw.debug.plugin`，首错后停止。`--exfw-rounds N` 指定本次调试的整套轮数，N 为正整数。动态模型正式执行只用 `execution.rounds`。动态模型自动关闭性能采集、解析和上传，确认 `capture_enabled` 为 `false`，按节点核对业务、`action_stats` 和清理。原配置、fixture 和 Trace 块保持不变。其他模型按各自配置执行。

判定真机通过时核对退出码、本次 `session_result.json` 对应节点的最终结果、目标断言和清理。收集、跳过、预期失败或未运行均不能判通过。以终端打印的本次输出目录定位结果。

## 正式执行

仅在需要正式执行、性能采集或上传时，先确认用户授权覆盖对应操作。核对 `project.yaml` 的 `execution.name` 不会覆盖已有目录、`testbeds` 指向正确角色，并按模型核对[轮次和重复次数](coding.md#用例循环与套件轮次)。动态模型同时核对 `test_models.dynamic_model` 下的 `capture`、`analysis`、`upload` 开关。在原测试套上执行常规命令，不加载调试插件。

```powershell
uv run python -m exfw.mcp.case_preflight "<完整 nodeid>" --pytest --testbed NAME
```

## 测试负载缩减

探索可以抽样，正式脚本保留指定的次数、时长、间隔和轮次。调试默认按原用例和完整单轮负载回放。用户要求抽样时，优先用现有参数覆盖，仅缩减无状态依赖的重复负载，保留决定触发、判据和清理的步骤。无法等价抽样时按原值执行或说明限制。

复验使用相同条件。报告实际轮次与抽样值，抽样通过仅覆盖已执行部分。

## 现场在哪里

每次调试写入 `execution.output_dir/debug_runs/<唯一编号>/` 下的会话目录，没有配置输出根目录时用 `outputs`。以终端打印的目录为准。`session_result.json` 的 `artifacts.case_dir` 相对于会话目录。

```text
<case_dir>/debug/          # 多设备时每个角色再分一个子目录
  scene.json               # 设备角色、失败阶段、采集时间、包名、Activity、尺寸和可用文件
  hierarchy.xml            # 未压缩控件树
  screenshot.png           # 与控件树顺序采集
```

setup 或 call 失败且已有设备时尽量采集，teardown、收集错误和未连接设备的失败不额外抓图。截图与树并非原子快照。密码节点的正文、描述、提示会移除，截图对应区域遮挡。树无效、密码区域无法确定或尺寸不符时跳过截图。其他个人信息仍可能出现，按敏感测试资料处理。采集失败查看 scene.json 的 errors 或 execution.log，不替换测试异常。

## 生成后立即回放

仅在获准生成后立即首次回放同一用例时，由生成方在释放 MCP 连接前逐台恢复本次探索引入且会影响回放的变化。保留原有登录与业务数据。无法安全恢复且影响回放时，说明阻塞并释放连接。

Debug 每次从用例要求的起点独立回放。已有脚本、其他用例及后续复跑均不做额外探索清理。初始化和收尾属于用例与框架。

## 何时交接设备

失败报告时抓现场，随后正常结束 Trace、日志和 fixture 清理，释放连接。动态模型的强停和 Home 在下一条用例开始时触发，首错停止避免了这次恢复。调试插件不主动退出应用，也不会阻止脚本本身的 finally、恢复设置、应用跳转或息屏。重新用 MCP 连接时先核对当前页面，完成排查后断开连接，后续回放的初始化和清理由用例与框架负责。


## 排查结果

已有失败产物时，按[调试诊断](diagnosis.md)读取异常、业务步骤和失败现场。
