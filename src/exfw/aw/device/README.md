# 单设备操作

`aw/device` 根据 SN 提供单台手机的连接和操作能力。测试床角色、连接集合和统一释放由模型或 Pytest 会话负责；动态模型在公共驱动上提供场景滑动和统计。

```text
aw/device/
├── __init__.py
├── errors.py
├── types.py
└── android/
    ├── driver.py              # 单设备入口，组合能力
    ├── connection.py          # 当前连接、重连、释放
    ├── backends/
    │   ├── adb.py             # 命令和文件传输
    │   └── uiautomator.py     # UIAutomator 连接、恢复和释放
    ├── capabilities/
    │   ├── base.py            # 能力共用同一连接
    │   ├── ui.py              # 查找、点击、输入、控件树
    │   ├── gestures.py        # slide、拖动、连续触摸、双指手势
    │   ├── navigation.py      # 返回、桌面、多任务、系统面板
    │   ├── apps.py            # 包名启动、停止、安装、卸载、查询
    │   ├── settings.py        # system / secure / global 设置读写
    │   ├── display.py         # 亮度、显示方向、自动旋转
    │   ├── honor_environment.py # 荣耀 Lux 读写、温控工具推送与执行
    │   ├── clock.py           # 系统时间与自动校时
    │   ├── files.py           # 推送、拉取、删除
    │   ├── screen.py          # 截图、录屏
    │   └── system.py          # 状态、信息、时间、重启
    ├── profiles/
    │   ├── __init__.py        # Android 参数配置
    │   └── honor.py           # 荣耀设备配置
    └── resources/             # 温控工具和 scrcpy
```

`AdbDriver` 组合能力对象，不继承操作 Mixin。所有能力共享一个 `AndroidConnection`，重连更新该连接中的句柄和尺寸，各能力无需重新创建。新功能加入对应能力类；网络能力有实际需求时再添加 `capabilities/network.py`。

```python
from exfw.aw.device import AdbDriver, Direction

with AdbDriver.connect("YOUR_SN") as device:
    device.slide(direction=Direction.UP, times=2)
    device.ui.click(text="设置")
    device.apps.start_activity("com.android.settings", ".Settings")
    device.apps.stop_app("com.android.settings")
```

驱动入口也提供 `click()`、`home()`、`stop_app(package_name)`、`screenshot()` 等常用操作。通用滑动只有 `slide()`，支持方向、起止坐标、steps、times 和 interval。`start_pkg(package_name)` 按包名启动。`start_app(app_name, max_pages=6)` 回到桌面首页，按图标实际文字或描述查找并启动。

连续触摸使用 `(起点, 终点, 持续秒数)` 的列表。坐标为当前显示区域的像素坐标，相邻段必须连续，起终点相同表示保持按下并停留。整个列表只按下一次，结束或失败时抬起：

```python
device.touch_path([
    ((200, 800), (200, 800), 0.8),
    ((200, 800), (200, 300), 0.5),
    ((200, 300), (200, 300), 1.0),
    ((200, 300), (200, 800), 0.5),
], interval=0.01)
```

移动按单调时钟插值。`interval` 是发送间隔目标，实际时序受电脑调度和 RPC 延迟影响，不适合直接作为严格滑动速度或毫秒级性能测量的依据。

`multi_touch()` 在一次 UIAutomator 调用中同时执行两根手指的直线轨迹，`duration` 单位为秒。当前后端只支持两指起终点，不支持任意数量触点或多段同步轨迹，超出范围会报错。双指缩放生成轨迹并复用该方法：

```python
device.multi_touch([
    ((200, 600), (400, 600)),
    ((800, 600), (600, 600)),
], duration=0.5)
device.pinch_in(center=(500, 600), radius=200, percent=80)
device.pinch_out(center=(500, 600), radius=200, percent=80)
```

`radius` 是外侧半径，`percent` 是从外侧半径收拢的百分比；放大使用相反轨迹。触点之间至少保留两个像素间距，避免完全重合。省略 `center/radius` 时按当前屏幕计算。驱动和能力的尺寸查询、方向滑动使用当前显示尺寸，覆盖旋转、分辨率和内外屏变化。

`start_pkg(package_name)` 启动应用的默认入口，`start_activity(package_name, activity)` 启动指定 Activity，Activity 可写相对类名或完整类名。`stop_app(package_name)` 必须提供非空包名，只停止该包，不查询当前前台，也不判断是否为桌面。应用能力不依赖系统信息能力。

`uninstall(package_name)` 卸载指定应用；后端返回失败时抛出 `OperationError`。

`start_intent(action, data=None, extras=None)` 通过 Intent action 启动页面，如 `device.start_intent("android.settings.LOCALE_SETTINGS")`。extras 支持字符串、整数和布尔值，命令参数统一转义；Android 返回错误时抛出异常。

荣耀环境模拟通过 `device.environment` 提供四个单步操作：`set_mock_ambient_lux()`、`get_mock_ambient_lux()`、`push_thermal_test()` 和 `set_mock_temperatures()`。设备层不记录原状态，不自动备份、设置权限、停止服务或恢复模拟。

模拟入口和参数含义依赖目标设备。环境准备、读回验证、备份和恢复由模型或用例通过现有 shell、文件和环境操作显式编排。完整用法见[显示模型](../../models/display/README.md)。

`screenshot(max_side=1280)` 按原图最长边等比缩小，单位为像素；原图较小则不放大。不传 `max_side` 时保留现有行为，默认返回原图，旧的 `scale_factor` 调用仍可用；指定 `max_side` 时优先按该限长处理。0、负数及非整数会抛出 `InvalidArgumentError`。返回类型仍为 ndarray。

缩放截图用于点击定位时，需将图中坐标换回设备坐标：`device_x = round(image_x * device_width / image_width)`，`device_y = round(image_y * device_height / image_height)`。尺寸可分别通过 `get_screen_size()` 和截图的 `shape[:2]` 获得。

录屏使用原有的 `start_snap()/stop_snap()` 或 `recording()` 上下文，返回的进程仍是 `subprocess.Popen`：

```python
with device.recording("screen.mp4", timeout=5):
    device.slide(direction=Direction.UP)
```

Windows 上 scrcpy 在隐藏的独立控制台中运行，停止时通过 `console_ctrl` 辅助进程发送 Ctrl+C，并等待文件封装完成。正常停止不调用 `terminate()`；超时才强制清理，并抛出 `OperationError`，不将可能损坏的视频当成成功结果。调用方式无需修改。

启动会等待 scrcpy 的录屏开始确认，最多 10 秒。默认 `save_log=False`，不生成日志文件；内部持续读取进程输出，只保留最近 8 KiB，供状态检查和错误提示使用。需要保存完整日志时显式开启：

```python
with device.recording("screen.mp4", save_log=True):
    device.slide(direction=Direction.UP)
# 使用 start_snap() 时也可传 save_log=True。
```

开启后日志写到视频旁的 `screen.mp4.log` 或 `screen.mkv.log`。启动失败、异常退出或缺少录屏完成确认时，异常包含输出末尾内容；开启日志时还包含路径。停止时的 `timeout` 是正常退出等待预算，强制清理会额外等待进程结束。用例已有异常时，录屏清理错误交给框架 logger，保留原始用例异常。

亮度和显示方向通过 `device.display` 或驱动同名方法操作：

```python
from exfw.aw.device import Orientation

device.set_auto_brightness(False)
device.set_brightness(128)
brightness = device.get_brightness()
device.set_orientation(Orientation.LEFT)
device.set_auto_rotation(True)
```

亮度 API 使用 Android 的 `screen_brightness` 整数设置值，默认范围为 0–255，可通过 `AndroidProfile(brightness_max=...)` 调整。它不是亮度条百分比、实际 nit 值，也不代表自动亮度下的实际背光。`set_brightness()` 不改变自动亮度模式。自动亮度、自动旋转和自动校时的开关均使用布尔值；设置会检查命令退出码并读回确认。

`get_orientation()` 从 ADB 的 `dumpsys input` 查询默认显示器的实际方向，返回 `Orientation`，包括 `NATURAL/LEFT/UPSIDE_DOWN/RIGHT`，相对设备自然方向定义，不假设平板自然方向一定是竖屏。查询按 `displayId=0` 选取视口，避免误读其他屏幕的方向，不依赖 UIAutomator 的 `deviceInfo` RPC。`set_orientation()` 使用 `wm user-rotation lock` 固定方向并等待生效；`set_auto_rotation(True)` 使用 `wm user-rotation free` 解除锁定并读回确认用户设置，关闭自动旋转时锁定当前实际方向。软件显示方向控制不能替代实际旋转或折叠动作。

通用设置提供 `device.settings.get/get_int/get_bool/put(namespace, key, ..., user="current")`，支持 `system/secure/global`。`get()` 在设置不存在时返回 `None`，类型查询遇到缺失或无效值会报错。系统属性、节点读取仍使用 `shell_cmd()`；该入口保持原有行为，新能力内部采用带退出码检查的命令执行。

系统时间使用带时区的 `datetime`；查询统一返回 UTC，不修改手机的时区设置：

```python
from datetime import datetime, timezone

device.set_datetime(datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc))
now = device.get_datetime()
device.set_auto_time(True)
```

默认校时后端先检查目标手机的 `cmd time_detector help`，使用手动时间建议和手机 uptime，并读回时间验证。成功后保留自动校时关闭的状态，失败时恢复原自动校时开关；需要恢复整个时间环境的用例由模型负责。`backend="shell"` 显式使用 `date`，需要设备进程具有设置时间的权限，不自动获取 root。不支持命令、权限不足或读回不符都会报错，不自动切换后端。

Android 的帮助命令可能在正常输出时返回 255，因此帮助查询按标题和支持命令判断能力，不按退出码判断。实际设置时间和修改自动校时的命令仍检查退出码及读回结果。

模板匹配是 `aw/cv` 的通用图像能力，不绑定 Android 连接。设备只提供截图，由模型或验证服务组合调用：

```python
from exfw.aw.cv import TemplateMatchCapability

result = TemplateMatchCapability.locate(
    image=device.screenshot(),
    template="template.png",
)
```

模板可以是路径、图片 bytes 或 ndarray。需要复用固定模板时，调用方可通过 `load_template()` 预先加载并按自身生命周期缓存。

Pytest 和 MCP 共用 `AdbDriver.connect()`。连接检查 ADB 在线状态，由 uiautomator2 按需部署并启动服务，再用控件树请求检查 UI 链路。动态模型在会话准备中单独尝试亮屏和解除锁屏。MCP 和其他测试模型直接沿用设备当前状态。

连接遇到服务启动失败、UIAutomation 掉线或 HTTP 异常时会再试一次。确认存在 UIAutomation 重复注册异常时，才在重试前清理当前设备上的匹配进程。清理失败会报告原始连接异常和清理失败原因。每次连接尝试由 uiautomator2 管理服务启动等待时间。

`reconnect()` 重新建立当前设备的句柄，`reset_uiautomator_service()` 可显式清理并重启服务。`close()` 停止本实例的录屏和持有的 UIAutomator 进程，释放驱动句柄。

默认使用荣耀配置以保持现有手机操作行为；其他设备可以通过 `profile=AndroidProfile(...)` 提供桌面包名和面板手势参数。厂商配置不会包含用例、Trace 或统计规则。

动态模型在 `models/dynamic/device` 包装公共的图标启动和滑动方法，保留场景统计。该模型不再引用旧 AI；`aw/ai` 的实现留待后续调整，不为它保留旧设备目录或入口。
