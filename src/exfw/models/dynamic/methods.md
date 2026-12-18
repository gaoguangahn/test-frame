# 性能动态模型脚本方法速查

基础驱动为 AdbDriver。动态模型的 DynamicDevice 在驱动上扩展 start_app、swipe 和桌面手势。基础驱动对应的滑动方法是 slide。下表按 DynamicCase 的写法举例，页面等待、弹窗策略和采集依赖该模型注入的对象。

MCP 返回的 resource_id 对应脚本的 resourceId，description 对应 description。element_id 和 parent_id 只在本轮探索中有效。脚本中按真实属性定位，不能把摘要里的合成标签当作 text。


### 设备操作 · self.device

下表列出编写用例常用的调用形式。定位、坐标、次数和输入内容取自本次用例与探索轨迹。

| 方法 | 参数和用法 |
| --- | --- |
| `start_app(app_name, max_pages=6)` | 按应用名称启动。框架负责在桌面查找图标，`max_pages` 是最多查找的页数。 |
| `stop_app(package_name)` | 必须传入已确认的目标包名。 |
| `click(...)`、`double_click(...)`、`long_click(...)` | 单击、双击或长按。用关键字指定目标，例如 `click(text="搜索")`、`long_click(resourceId=...)`、`double_click(point=(0.35, 0.72))`。三者也支持 `description` 和已查到的 `obj`。 |
| `find_element(..., timeout=1)` | 按 `text`、`description` 或 `resourceId` 查找，返回控件对象或 `None`。可读取对象的 `info`，也可传给 `click(obj=...)` 等方法。 |
| `set_text(text, obj=None)` | 对应探索动作 `input_text`。默认在已聚焦的输入框输入原文，也可传入已定位的输入框。 |
| `swipe(direction=..., times=1, interval=1.0)` | 按手指移动方向滑动。从 `exfw.aw.device` 导入 `Direction`，选 `UP`、`DOWN`、`LEFT` 或 `RIGHT`。坐标滑动改用 `swipe(start=(x1, y1), end=(x2, y2), times=..., interval=...)`。间隔以秒计。 |
| `home_slide(...)` | 桌面手势，参数与 `swipe` 相同。翻页、进出负一屏或打开资源库时，沿用探索确认的方向或起止点。 |
| `home_search_slide()` | 在桌面下滑打开搜索。若目标设备的搜索入口是上滑，使用 `home_slide(direction=Direction.UP)`。 |
| `drag(start, end, duration)` | 从起点拖到终点，两个端点均为坐标对，时长以秒计。 |
| `back()`、`home()`、`open_multitask()` | 分别返回上一页、返回系统桌面、打开多任务。默认 `method="key"`，需要测量手势时传 `method="swipe"`。 |
| `open_control()`、`open_notification()` | 分别打开控制中心、通知栏。通知栏支持 `method="key"` 或 `"swipe"`。 |

MCP 返回的 `click_point` 是 `[x, y]`。采用坐标时，按轴除以 1000 并组成坐标对，例如 `[278, 325]` 写为 `point=(0.278, 0.325)`。如果某轴等于 1000，用当前屏幕该轴的最后一个像素，避免底层将 `1.0` 解释为像素值。用例明确指定等待时长的 `wait` 写为 `time.sleep(秒数)`。

### 页面验证与遮挡处理

| 方法 | 参数和返回值 |
| --- | --- |
| `self.page_waiter.wait_ui(judge_elements, ...)` | 传非空条件字典。支持 `text`、`textContains`、`description`、`descriptionContains`、`resourceId`、`resourceIdMatches`。各项分别检查存在性，列表中的每个值都须出现。满足条件返回 `True`，超时返回 `False`。 |
| `self.page_waiter.wait_activity(activity, ...)` | `activity` 是目标 Activity 的完整类名。匹配当前顶层 Activity 时返回 `True`，超时返回 `False`。 |
| `self.popup_handler.handle(watcher=None, cv=False)` | 在当前界面尝试处理一次，执行了处理动作返回 `True`。 |
| `self.popup_handler.handle_continuously(watcher=None, cv=False, *, timeout=5.0, interval=0.5)` | 在整个时间窗口内反复尝试，返回处理次数。适用于延迟出现或连续出现多个遮挡的场景。 |

两个等待方法均接受关键字参数 `timeout=5.0`、`interval=1.0`（秒）、`watcher=None` 和 `cv=False`。每轮先检查目标条件，连续两次未满足时尝试处理遮挡，再继续等待。

### 步骤与性能采集

| 方法 | 参数和用法 |
| --- | --- |
| `self.step(description, *, screenshot=None)` | 用简短中文记录接下来要做的步骤。`screenshot` 省略时沿用框架配置。 |
| `self.tracer.collect(serial, name, *, description="")` | 用 `with` 包住要测量的动作。`serial` 传 `self.device.serial`，`name` 用[性能动态模型规范](CASE_GUIDE.md)规定的类型与编号，`description` 用中文说明本次测量的动作。 |
