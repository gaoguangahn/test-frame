# 检查、回放与调试产物

在 EXFW 工程根目录执行。先核对用例上级的 `conftest.py`，按目标模型指南加载插件。全新工作区按[首次使用](../../docs/ai/README.md)配置环境。明确测试床并核对设备、前置状态、采集和上传配置。试跑选定用例前，先释放 MCP 连接。

用收集命令确认完整 nodeid（含参数化编号）。随后按授权执行同一个节点，命令中的路径、类名和测试床名替换成项目实际值。有自定义项目配置时传 `--project-config PATH`。

```powershell
uv run python -m pytest --collect-only -q tests/display/test_example.py
uv run python -m pytest -p exfw.debug.plugin "tests/display/test_example.py::TestExample::test_case" --testbed NAME
```

按次显式加载调试插件。插件在首个失败后停止后续调度，有多轮配置时只走一轮。Trace、分析和上传仍由测试配置决定。

判定真机通过时核对 pytest 退出码及本次 `session_result.json` 对应节点的最终结果，并确认目标断言和清理实际执行。收集成功、跳过、预期失败或未运行均不能判通过。以终端打印的本次输出目录定位结果。

## 现场在哪里

每次调试写入 `execution.output_dir/debug_runs/<唯一编号>/` 下的会话目录，没有配置输出根目录时用 `outputs`。以终端打印的目录为准。`session_result.json` 的 `artifacts.case_dir` 相对于会话目录。

```text
<case_dir>/debug/          # 多设备时每个角色再分一个子目录
  scene.json               # 设备角色、失败阶段、采集时间、包名、Activity、尺寸和可用文件
  hierarchy.xml            # 未压缩控件树
  screenshot.png           # 与控件树顺序采集
```

setup 或 call 失败且已有设备时尽量采集，teardown、收集错误和未连接设备的失败不额外抓图。截图与树并非原子快照。密码节点的正文、描述、提示会移除，截图对应区域遮挡。树无效、密码区域无法确定或尺寸不符时跳过截图。其他个人信息仍可能出现，按敏感测试资料处理。采集失败查看 scene.json 的 errors 或 execution.log，不替换测试异常。

## 何时交接设备

失败报告时抓现场，随后正常结束 Trace、日志和 fixture 清理，释放连接。动态模型的强停和 Home 在下一条用例开始时触发，首错停止避免了这次恢复。调试插件不主动退出应用，也不会阻止脚本本身的 finally、恢复设置、应用跳转或息屏。重新用 MCP 连接时先核对当前页面，完成排查后再恢复初始状态并断开连接。


## 排查结果

已有失败产物时，按[调试诊断](../knowledge/debugging/diagnosis.md)读取异常、业务步骤和失败现场。
