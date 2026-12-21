# 调试用例与保留失败现场

生成脚本不会触发试跑。可让 [debug-case](../../skills/debug-case/SKILL.md) 指导 Agent 调试，也可在框架虚拟环境中单独运行插件。示例中的节点和测试床替换为项目实际值。

```powershell
python -m pytest -p exfw.debug.plugin "tests/display/test_example.py::TestExample::test_case" --testbed NAME
```

使用已有 exfw pytest 插件的项目才有运行上下文。不要把调试插件永久注册到 conftest.py。显式加载后首个失败停止后续调度，已配置的多轮缩为一轮，未配置轮次时仍走原生 pytest。默认不额外改变模型的 Trace、分析、上传或环境恢复策略，运行前检查项目配置。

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

## 复用框架现有产物

| 排查问题 | 现有入口 | 使用方式 |
|---|---|---|
| 哪次执行失败 | [插件入口](../../src/exfw/pytest_framework/plugin.py) 和 [会话结果](../../src/exfw/pytest_framework/result/models.py) | 在本次输出目录的 `session_result.json` 中按测试床、轮次和完整 nodeid 查找 `rounds[].cases[]`，保留参数化编号 |
| 失败在哪里 | [异常提取](../../src/exfw/pytest_framework/core/failure.py) 和 [阶段合并](../../src/exfw/pytest_framework/hooks/case_results.py) | 先读 `failure` 的 phase、type、message、file、line、code，再读 `longrepr` 的各阶段错误。首个失败优先，清理错误也要报告 |
| 失败前做了什么 | [框架日志和步骤](../../src/exfw/pytest_framework/README.md) | 结合 `steps` 与同次 `execution.log` 查看操作。最后一个业务步骤不一定是出错操作 |
| 失败时屏幕是什么 | [动态模型钩子](../../src/exfw/models/dynamic/dynamic_pytest/plugin.py) 和 [动态基类](../../src/exfw/models/dynamic/base_case.py) | call 失败时在 pytest 清理前采集。读取 `extensions.dynamic_model.failure_scene` 的 package、activity、screenshot。截图路径相对本次产物根目录，字段可能缺失 |
