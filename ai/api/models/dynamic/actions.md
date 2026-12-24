# 动态设备动作与统计

主机通过 `self.device` 调用模型包装。未扩展的方法转发给 [AW](../../aw/device/INDEX.md)。辅助机使用原生 AW。动作计数与 [Trace 采集](../../../coding/models/dynamic/trace.md) 各自独立。

## 图标启动与桌面识别

### `start_app` · 从桌面启动并记录翻页

`self.device.start_app`  [DynamicLauncherMixin.start_app](../../../../src/exfw/models/dynamic/device/launcher.py#L11)

启动参数同 [AW 启动](../../aw/device/navigation.md#启动与跳转)。例如 `self.device.start_app("百度")`，实际翻页走 `home_slide`，翻页和启动分别统计。无需手动补滑动。

### `find_page_icons` · 读取当前桌面图标

`self.device.find_page_icons(desktop_package: str) -> dict`  [DynamicLauncherMixin.find_page_icons](../../../../src/exfw/models/dynamic/device/launcher.py#L15)

只需识别当前桌面页时，传桌面包名给 `find_page_icons`，返回图标名称到中心坐标的字典。缺少边界的值可能为 `None`。

## 场景滑动

从 `exfw.aw.device` 导入 `Direction`。方向表示手指移动方向，步数和间隔见 [AW 手势](../../aw/device/gestures.md#滑动与拖动)。直接调用 `slide` 会跳过场景统计。

### `swipe` · 滑动应用内容或多任务卡片

`self.device.swipe(*, start: tuple[int, int] | None=None, end: tuple[int, int] | None=None, direction: Direction | None=None, steps: int=10, times: int=1, interval: float=1.0)`  [DynamicScenarioMixin.swipe](../../../../src/exfw/models/dynamic/device/scenarios.py#L8)

支持方向或起止点，按 `times` 计数。例如 `self.device.swipe(direction=Direction.UP, times=3)`。

### `home_slide` · 桌面滑动或上滑搜索

`self.device.home_slide(*, start: tuple[int, int] | None=None, end: tuple[int, int] | None=None, direction: Direction | None=None, steps: int=10, times: int=1, interval: float=1.0)`  [DynamicScenarioMixin.home_slide](../../../../src/exfw/models/dynamic/device/scenarios.py#L29)

单独记录桌面滑动次数。可传方向或起止点，例如 `self.device.home_slide(direction=Direction.UP)`。

### `hiboard_slide` · 进出负一屏

`self.device.hiboard_slide(*, direction: Direction, steps: int=10)`  [DynamicScenarioMixin.hiboard_slide](../../../../src/exfw/models/dynamic/device/scenarios.py#L50)

按现场方向滑动一次，例如 `self.device.hiboard_slide(direction=Direction.RIGHT)`。进出均走此方法。

### `home_search_slide` · 桌面下拉搜索

`self.device.home_search_slide(*, steps: int=10)`  [DynamicScenarioMixin.home_search_slide](../../../../src/exfw/models/dynamic/device/scenarios.py#L55)

方向固定向下，`steps` 调整手势步数。上滑唤起搜索的设备改用 `home_slide`。

## 同名动作与统计

主机动作经 `self.device` 包装后计数。点按参数见 [AW 点按](../../aw/device/ui.md#点击双击与长按)，启动与导航参数见 [AW 应用与导航](../../aw/device/navigation.md)。

### `click` · 单击并记录动作

`self.device.click`  [DynamicDevice.click](../../../../src/exfw/models/dynamic/device/device.py#L50)

接收控件、选择器或 `point`。例如 `self.device.click(point=(0.75, 0.25))`。

### `double_click` · 双击并记录动作

`self.device.double_click`  [DynamicDevice.double_click](../../../../src/exfw/models/dynamic/device/device.py#L69)

连续点击两次，`duration` 为两次点击之间的秒数。例 `self.device.double_click(text="图片")`。

### `long_click` · 长按并记录动作

`self.device.long_click`  [DynamicDevice.long_click](../../../../src/exfw/models/dynamic/device/device.py#L90)

`duration` 为持续按住的秒数。例 `self.device.long_click(text="文件", duration=1.5)`。

### `start_pkg` · 按包名启动并记录动作

`self.device.start_pkg`  [DynamicDevice.start_pkg](../../../../src/exfw/models/dynamic/device/device.py#L46)

测试指定包名启动时用 `self.device.start_pkg(package_name)`，不经过桌面图标查找。

### `open_control` · 打开控制中心并计数

`self.device.open_control`  [DynamicDevice.open_control](../../../../src/exfw/models/dynamic/device/device.py#L115)

调用 `self.device.open_control()`，手势由设备配置决定。

### `open_notification` · 展开通知栏并计数

`self.device.open_notification`  [DynamicDevice.open_notification](../../../../src/exfw/models/dynamic/device/device.py#L119)

默认使用按键方式，手势方式传 `method="swipe"`。

### `home` · 返回系统桌面

`self.device.home`  [DynamicDevice.home](../../../../src/exfw/models/dynamic/device/device.py#L111)

仅 `self.device.home(method="swipe")` 计入退出动效，默认按键 Home 不计入。

## 设备属性与计数

以下属性透传 [AW 驱动](../../aw/device/driver.md#设备属性)。

### `serial` · 主机序列号

`self.device.serial`  [DynamicDevice.serial](../../../../src/exfw/models/dynamic/device/device.py#L22)

用作 `self.tracer.collect` 的设备标识。

### `model` · 主机型号

`self.device.model`  [DynamicDevice.model](../../../../src/exfw/models/dynamic/device/device.py#L26)

读取当前主机的型号信息。

### `width` · 主机屏幕宽度

`self.device.width`  [DynamicDevice.width](../../../../src/exfw/models/dynamic/device/device.py#L30)

单位像素。

### `height` · 主机屏幕高度

`self.device.height`  [DynamicDevice.height](../../../../src/exfw/models/dynamic/device/device.py#L34)

单位像素。

### `logger` · 主机日志器

`self.device.logger`  [DynamicDevice.logger](../../../../src/exfw/models/dynamic/device/device.py#L38)

获取主机驱动绑定的日志对象。

### `device` · 底层

`self.device.device`  [DynamicDevice.device](../../../../src/exfw/models/dynamic/device/device.py#L42)

UIAutomator 对象 仅传给明确要求该类型的接口。直接操作它会绕过模型计数。

### `snapshot` · 读取动作统计快照

`self.action_stats.snapshot() -> dict[str, int]`  [ActionStatsRecorder.snapshot](../../../../src/exfw/models/dynamic/action_stats.py#L40)

返回方法名到累计次数的字典。

### `record` · 累加动作计数

`self.action_stats.record(method_name: str, count: int=1) -> None`  [ActionStatsRecorder.record](../../../../src/exfw/models/dynamic/action_stats.py#L34)

由模型包装器在动作成功后调用。用例无需为已包装动作重复计数。
