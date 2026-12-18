# 选择模型与入口

先看现有基类、所在目录和 conftest.py，修改已有脚本时保留它的测试模型。新增用例优先按用户指定模型。仅有“滑动”“查看日志”等描述不能说明需要采集性能 Trace。业务意图明确时直接选择，多个模型会产生不同测试结论时再澄清。

| 任务 | 模型及指南 | 脚本入口 |
| --- | --- | --- |
| 普通设备操作、通用 UI 或日志检查 | [generic](../../../src/exfw/models/generic/CASE_GUIDE.md) | GenericCase |
| 动效、启动、页面切换等性能采集 | [dynamic](../../../src/exfw/models/dynamic/CASE_GUIDE.md) | DynamicCase |
| 亮度、环境光、显示算法日志与配置 | [display](../../../src/exfw/models/display/CASE_GUIDE.md) | DisplayCase |

新模型按 src/exfw/models/<模型>/CASE_GUIDE.md、README.md、base_case.py 和 examples/ 查找，无需把新模型加入本表。检查基类及其 fixture 实际注入的属性。示例提供结构和惯例，方法签名以当前代码为准，业务写法以模型指南为准。

- 通用插件 exfw.pytest_framework.plugin 负责测试床、轮次和结果。核对上级 conftest.py，避免重复注册。模型可有附加插件。遵循现有的 tests/ 目录约定，文件 test_*.py、类 Test*、方法 test_*。
- BaseTestCase 提供 self.test_logger、self.case_artifacts.case_dir、self.current_round 等，不主动连接手机。仅分析已有文件时可用普通 pytest 或该基类，无需测试床。
- DeviceCase 增加 self.step("说明")、self.devices 和 self.device。默认取 main 或唯一设备，多机无 main 时显式按角色访问。GenericCase 与 DisplayCase 各自扩展它。DynamicCase 单独注入动态设备。
- 测试方法不重复创建设备连接，不在脚本里调用 MCP。仅用例自行创建的采集进程、临时设置等由用例负责收尾。运行方式见 [项目说明](../../../README.md)。
