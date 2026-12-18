# 通用设备用例

普通 Android 操作、多设备协作和应用日志检查使用 [GenericCase](base_case.py)。上级 conftest.py 加载 exfw.pytest_framework.plugin，设备由项目测试床提供。只分析已有日志文件、无需手机时，直接用 pytest 或 BaseTestCase。

- self.device 是 main 或唯一的 AdbDriver。多机用 self.devices["角色名"]。self.step("描述") 单独调用。self.ai 是可选的运行期 AI，生成普通可回放脚本时优先使用确定性方法。
- 使用 start_pkg、click、slide、back 等驱动方法。不要假设有动态模型的 start_app、swipe、page_waiter、tracer 或显示模型的 display。需要等待可使用 exfw.aw.verify.common_verify.CommonWaiter。先确认已进入目标页面，再进行断言。
- 检查关键词时明确日志来源、触发动作和有效时间窗。已有日志采集器可复用，主动启动的采集器必须停止。若没有触发操作，只在用户要求的观察窗口内读取。历史日志、启动失败和超时不能当作命中。
- 已知关键词和包名即可编写。MCP 不提供 logcat 读取，UI 现场不能证明日志内容。缺少真实日志格式时先看用户样本和现有解析代码。
- 参考 [启动应用后等待新日志](examples/launch_log.py)。示例包名与关键词需替换。按项目配置运行 `python -m pytest tests/generic/test_x.py --testbed NAME`。
