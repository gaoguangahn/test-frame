# 显示模型

[DisplayCase](../../../../src/exfw/models/display/base_case.py) 复用 [DeviceCase 的多机和步骤](../../INDEX.md)。主设备直接调用 [AW](../../aw/device/INDEX.md)，没有动态模型的手势或采集包装。两个专属对象绑定主设备，在用例结束时自动关闭配置管理器、停止日志。

| 需求 | 入口 |
| --- | --- |
| 亮度、自动亮度、旋转 | [self.device](../../aw/device/display.md) |
| 荣耀环境光与温控模拟 | [AW 环境接口使用示例](environment.md) |
| 校验算法是否生效 | [self.display_logs](logs.md) |
| 读取、临时修改和恢复 XML | [self.display_config](config.md) |

[编码规范与清理](../../../coding/models/display/GUIDE.md)
