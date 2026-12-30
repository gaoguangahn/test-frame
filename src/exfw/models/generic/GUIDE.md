---
name: generic
description: 普通 Android 操作、多设备协作和应用日志检查。
base_class: GenericCase
aux_device: 'self.devices["角色名"]'
bindings:
  BaseTestCase: self
  DeviceCase: self
  GenericCase: self
---

# 通用设备用例

普通 Android 操作、多设备协作和应用日志检查使用 [GenericCase](base_case.py)。上级 conftest.py 加载 exfw.pytest_framework.plugin，设备由项目测试床提供。只分析已有日志文件、无需手机时，可编写普通 pytest 测试函数或继承 `BaseTestCase`。

## 编写用例

优先直接调用能满足需求的 AW 方法。已有可靠做法时，不为假设中的失败预写多套定位、重试或降级逻辑。

- 主机用 `self.device`，多机按测试床角色用 `self.devices["角色名"]`。操作与等待查 `search_api` / `get_api`。
- 按需用 [AW](../../aw/README.md#页面等待与遮挡) 的 `PageWaiter(device)` 或 `PopupHandler(device)`，按设备分别创建。`get_api` 返回导入和构造示例，辅助机查询加 `role="aux"`。
- 仅用于清理的页面切换放在 fixture 收尾，或在测试方法中用 `request.addfinalizer(self.device.home)` 登记。多机分别绑定对应角色的回调。业务要求的返回和终态验证仍在方法内执行。
- 只有需要日志断言时查[日志窗口与清理](logs.md)。

## 交付自查

按指定路径、轮次和预期核对动作与结果，多机分别检查各角色的前置条件和收尾。
