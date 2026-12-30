# 多设备协作

- 先把业务角色对应到测试床的设备名和 `serial`，确认双方账号、联系人和授权范围。角色不明确时先澄清，不按 ADB 列表顺序猜测。
- 分别调用 `connect_device(serial=...)`，无需断开上一台。重复连接会复用连接并刷新该机。为每个角色保留各自的最新 `observation_id`，动作、控件查询和截图都用目标设备的编号。按回执中的 `serial` 更新对应角色，`element_id` 只在所属快照内有效。
- 多台已连接时，`observe`、`find_apps` 和[系统状态查询](system.md)都要指定 `serial`。息屏无快照时用 `unlock(serial=...)`。仅连接一台时可省略。
- 设备之间的通知、通话等事件不会自动刷新对端快照。主叫发出呼叫后，在被叫端 `observe(serial=...)` 确认来电再接听，随后刷新主叫端确认接通。截图和控件查询只读缓存。接收端限时等待触发结果，避免重复发起。
- 结束或交接 pytest 前，对本次连接的设备逐台 `disconnect_device(serial=...)`。确定所有连接都可释放时用 `disconnect_device(all_devices=true)`。

## 写入脚本

- 主机业务动作使用 `self.device`。动态模型只对 `main` 采集性能和统计业务动作，直接操作原始主机驱动可能绕过统计。
- 辅助机按实际角色名访问，例如 `receiver = self.devices["receiver"]`。已有测试方法的 `devices["receiver"]` 也可用。查辅助机方法传 `role="aux"`。各端按需创建独立实例，例如 `receiver_waiter = PageWaiter(receiver)`。动态主机复用 `self.page_waiter` 和 `self.popup_handler`。
- 接收端限时等待对端事件，失败信息注明角色和所处步骤。各端分别恢复本次改动。
