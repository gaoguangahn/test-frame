# 应用启动与系统导航

按用例指定路径选择 `self.device` 的入口。启动返回后若下一步依赖界面就绪，按[动作衔接](../../../coding/framework/GUIDE.md#脚本中的动作衔接)安排等待。

## 启动与跳转

### `start_app` · 按桌面图标启动

`self.device.start_app(app_name: str, max_pages: int=6)`  [AdbDriver.start_app](../../../../src/exfw/aw/device/android/driver.py#L320)

例如 `self.device.start_app("百度")`。从桌面首页按实际图标文字或描述查找，`max_pages` 为正整数。找不到时抛出 `OperationError`。

### `start_pkg` · 按包名启动

`self.device.start_pkg(package_name: str)`  [AdbDriver.start_pkg](../../../../src/exfw/aw/device/android/driver.py#L324)

打开应用默认入口，例如 `self.device.start_pkg("com.android.settings")`。

### `start_activity` · 打开指定

`self.device.start_activity(package_name: str, activity: str)`  [AdbDriver.start_activity](../../../../src/exfw/aw/device/android/driver.py#L327)

Activity 传包名和相对或完整类名。例如 `self.device.start_activity("com.android.settings", ".Settings")`。

### `start_intent` · 发送

`self.device.start_intent(action: str, *, data: str | None=None, extras: Mapping[str, str | int | bool] | None=None) -> str`  [AdbDriver.start_intent](../../../../src/exfw/aw/device/android/driver.py#L330)

Intent 打开页面 @19-26

## 停止、卸载与安装

### `stop_app` · 停止应用

`self.device.stop_app(package_name: str)`  [AdbDriver.stop_app](../../../../src/exfw/aw/device/android/driver.py#L334)

按包名强制停止应用，保留安装和数据。

### `uninstall` · 卸载应用

`self.device.uninstall(package_name: str) -> None`  [AdbDriver.uninstall](../../../../src/exfw/aw/device/android/driver.py#L337)

移除指定包，卸载失败抛出 `OperationError`。仅在用例明确要求卸载时调用。

### `list_packages` · 列出已安装应用

`self.device.apps.list_packages() -> list[str]`  [AppsCapability.list_packages](../../../../src/exfw/aw/device/android/capabilities/apps.py#L15)

通过 `self.device.apps` 返回包名列表，不能直接当作桌面图标名称使用。

### `info` · 查询应用信息

`self.device.apps.info(package_name: str)`  [AppsCapability.info](../../../../src/exfw/aw/device/android/capabilities/apps.py#L19)

传包名，返回底层 ADB 的应用元数据查询结果。

### `install` · 安装

`self.device.apps.install(apk_path)`  [AppsCapability.install](../../../../src/exfw/aw/device/android/capabilities/apps.py#L11)

APK `apk_path` 指向电脑端安装包，返回底层 ADB 安装结果。

## 系统导航与面板

带 `method` 参数的方法默认按键，传 `"swipe"` 改用手势。

### `back` · 返回上一页

`self.device.back(method: str='key')`  [AdbDriver.back](../../../../src/exfw/aw/device/android/driver.py#L308)

模拟系统返回，例如 `self.device.back()`。实际返回位置取决于应用返回栈。

### `home` · 回到系统桌面

`self.device.home(method: str='key')`  [AdbDriver.home](../../../../src/exfw/aw/device/android/driver.py#L305)

发送 Home 操作，应用通常保留在后台。例如 `self.device.home(method="swipe")`。

### `open_multitask` · 打开多任务

`self.device.open_multitask(method: str='key')`  [AdbDriver.open_multitask](../../../../src/exfw/aw/device/android/driver.py#L311)

调出最近任务界面。需要进入某个应用时再选择对应卡片。

### `open_notification` · 展开通知栏

`self.device.open_notification(method: str='key')`  [AdbDriver.open_notification](../../../../src/exfw/aw/device/android/driver.py#L317)

默认通过 UIAutomator 展开。手势方式按设备配置从屏幕顶部下拉。

### `open_control` · 展开控制中心

`self.device.open_control()`  [AdbDriver.open_control](../../../../src/exfw/aw/device/android/driver.py#L314)

按设备配置执行控制中心手势，无需传入方向或坐标。
