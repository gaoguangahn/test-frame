# 通用设备用例

普通 Android 操作、多设备协作和应用日志检查使用 [GenericCase](../../../../../src/exfw/models/generic/base_case.py)。上级 conftest.py 加载 exfw.pytest_framework.plugin，设备由项目测试床提供。只分析已有日志文件、无需手机时，直接用 pytest 或 BaseTestCase。

## 探索前需要确认的信息

- 涉及新 UI 路径时，确认目标应用、入口定位和操作后的页面或状态。只验证日志时，先从需求和已有样本确认来源、触发动作及关键词。

## 编写用例

优先直接调用能满足需求的 AW 方法。定位按[控件与坐标选择原则](../../../shared/locators.md)处理。已有可靠做法时，不为假设中的失败预写多套定位、重试或降级逻辑。

- self.device 是 main 或唯一的 AdbDriver。多机用 self.devices["角色名"]。self.step("描述") 单独调用。self.ai 是可选的运行期 AI，生成普通可回放脚本时优先使用确定性方法。
- 使用 AW 的 `start_pkg`、`start_app`、`click`、`slide`、`back` 等驱动方法。动态模型的 `swipe`、`page_waiter`、`tracer` 和显示模型的 `display_logs` 由各自的模型提供。需要等待可使用 exfw.aw.verify.common_verify.CommonWaiter。先确认已进入目标页面，再进行断言。
- 日志断言先定义来源、触发动作与有效时间窗。没有触发操作时，按用户要求限定观察窗口。
- MCP 不提供 logcat 读取。缺少真实日志格式时查看用户样本和现有解析代码。
- 参考 [启动应用后等待新日志](examples/launch_log.py)。示例包名与关键词需替换。按项目配置运行 `python -m pytest tests/generic/test_x.py --testbed NAME`。

## 交付自查

- 日志检查划定本次观察窗口。普通 logcat 会先输出历史缓冲区，启动采集后等待几秒再搜索整个文件会误判。若允许写日志标记，参考示例确认唯一开始标记到达后再计时，仅检查开始和结束标记之间的内容。也可使用可靠的设备时间边界。不要清空历史日志。
- 检查采集进程、边界和超时，缺少边界或采集异常应报错。历史日志、启动失败和超时不能当作命中。验证关键词未出现时也需完整覆盖指定时间。优先复用已有采集器，自建采集在 `finally` 释放。
