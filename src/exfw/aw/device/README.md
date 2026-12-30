# 单设备操作

`aw/device` 根据 SN 提供单台手机的连接和操作能力。测试床角色、连接集合和统一释放由模型或 Pytest 会话负责；动态模型在公共驱动上提供场景滑动和统计。

[用例 API 查询与维护](../../../../docs/ai/README.md#按需查询脚本-api)

## 连接与基础命令

只需要 ADB 时，从 `exfw.aw.device` 导入 [AdbCommands](android/adb.py)。`AdbCommands(serial)` 固定操作这一台设备，命令、文件传输和后台进程都按指定 SN 执行，无需启动 UIAutomator。`shell_checked()` 在命令退出码非零时抛出异常。批量读取需要区分标准输出和错误输出时使用 `shell_result()`。调用方负责停止 `start_process()` 启动的进程。

Pytest 用例和 MCP 共用 [AdbDriver](android/driver.py) 的连接逻辑。连接检查 ADB 在线状态，由 uiautomator2 按需部署并启动服务，再用控件树请求检查 UI 链路。动态模型在会话准备中单独尝试亮屏和解除锁屏。MCP 和其他测试模型直接沿用设备当前状态。

连接遇到服务启动失败、UIAutomation 掉线或 HTTP 异常时会再试一次。确认存在 UIAutomation 重复注册异常时，才在重试前清理当前设备上的匹配进程。清理失败会报告原始连接异常和清理失败原因。每次连接尝试由 uiautomator2 管理服务启动等待时间。

`reconnect()` 重新建立当前设备的句柄，`reset_uiautomator_service()` 可显式清理并重启服务。`close()` 停止本实例的录屏和持有的 UIAutomator 进程，释放驱动句柄。

默认使用荣耀配置以保持现有手机操作行为；其他设备可以通过 `profile=AndroidProfile(...)` 提供桌面包名和面板手势参数。厂商配置不会包含用例、Trace 或统计规则。
