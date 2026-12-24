# 性能动态模型

`self.device` 是主机 [DynamicDevice](../../../../src/exfw/models/dynamic/device/device.py)。先按下表选入口。没有扩展的公开动作直接转发 [AW 驱动](../../aw/device/INDEX.md)。辅助机从测试函数的 `devices[角色名]` 获取，使用普通 AW，不计主机统计。

| 场景 | 写入脚本的入口 |
| --- | --- |
| 桌面图标启动 | `self.device.start_app`，内部翻页走 `home_slide`，无需手工补计数 |
| 指定按包启动、点按、Home、控制中心、通知栏 | `self.device` 同名方法自动经过包装，避免从 `.ui`、`.apps`、`.navigation` 绕过统计 |
| 应用或多任务卡片滑动、桌面翻页、负一屏、桌面搜索 | [场景动作](actions.md) 依次选 `swipe`、`home_slide`、`hiboard_slide`、`home_search_slide`，直接用 AW 的 `slide` 会漏场景统计 |
| 记录步骤、截图、Trace | [self.step 与 self.tracer](capture.md) |
| 等待、验证、偶发遮挡 | [self.page_waiter 与 self.popup_handler](popup.md) |

[什么时候验证](../../../coding/models/dynamic/GUIDE.md#什么时候检查页面) · [哪些动作采 Trace](../../../coding/models/dynamic/trace.md)。动作统计不会自动生成 Trace。
