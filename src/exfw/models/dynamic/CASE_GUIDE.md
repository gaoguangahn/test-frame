# 性能动态模型用例编码规范

性能动态模型用例使用 exfw。用例类继承 `DynamicCase`，通过框架注入的 `self.device`、`self.page_waiter`、`self.popup_handler` 和 `self.tracer` 完成设备操作、页面验证、遮挡处理和性能采集。

## 接入与参考

测试床必须有 main。套件加载 exfw.pytest_framework.plugin 和 exfw.models.dynamic.dynamic_pytest.plugin，见 [配置和执行](README.md)。self.step 单独调用。手势 home(method="swipe") 计入退出统计，普通按键 home 不计入。模拟键盘可用 self.keyboard_factory(self.device).input_text，先确认用例旁 resources/keyboard/<device.model>/ 资源。

- [启动与偶发登录](examples/reader_shelf.py) 展示共享 watcher、页面断言和返回桌面。
- [循环滑动](examples/scroll_loop.py) 展示连续动作与跨轮编号。
- 参数与返回值按需查 [动态模型方法](methods.md)。

## 编写过程中确认

用 list_actions(model="dynamic") 查看可用方法。需要真机时通过 call_action 调用。应用内滑动优先用 dynamic.swipe，桌面和负一屏用对应场景方法。应用名不确定时先在桌面核实图标文字或描述。已知图标名且需从桌面启动时用 dynamic.start_app，脚本写 self.device.start_app。它内部已经处理回首页、查找和翻页。测量这些中间动作本身时再分别处理。

逐项核对保留的点击是否引发 Activity 切换，包含进入和退出页面。缺少证据且允许探索时，观察该点击前后及页面稳定后的 Activity。记录可选遮挡的识别条件和关闭手段，区分用户要验证的业务弹窗。未确认切换时不要虚构 Trace 依据。

## 用例写法

### 组织步骤与断言

按桌面图标启动应用时，把已核实的图标名称传给 `self.device.start_app(app_name=...)`。该方法自动回到桌面首页，逐页按 text 或 description 查找。只有明确要求按包启动时才直接用 `start_pkg`。

文件、类和测试方法用简短名称体现应用和核心场景。按用户要求的顺序编排动作，在有意义的操作前调用 `self.step(...)`。用例内部的重复块用循环表达，单次动作支持的连续滑动次数直接传 `times`。

相邻业务步骤之间留一个空行。循环体内的进入、浏览、返回也按步骤分段。动作与紧随其后的等待写在一起。

在用户要求验证的位置写断言。例如“开启蓝牙，验证已开启，再关闭”应在关闭前断言。验证页面特征时写 `assert self.page_waiter.wait_ui(...), "预期出现的内容"`。验证开关时可用 `find_element` 获取目标，先确认对象存在，再断言 `obj.info["checked"]`。若只能观察到开启与关闭时不同的 UI 特征，用足以区分两种状态的特征写断言。

### 动作后的等待

应用启动后默认 `time.sleep(3)`。点击、输入、导航、滑动等普通设备操作后默认 `time.sleep(2)`，给界面动效和设备响应留出时间，再开始下一步。采集 Trace 的动作，将这段等待紧跟在动作之后，写在同一个 `with self.tracer.collect(...)` 块内，覆盖动作后的动效。页面断言写在采集块外。

同一段间隔只等待一次。用例已指定时长时按指定值执行。例如连续滑动间隔 3 秒时传 `interval=3`，跨两次滑动调用的间隔也按 3 秒衔接；整组结束后再按普通动作收尾。显式等待、步骤说明和断言本身无需追加默认等待。

### 集中定义 watcher，在需要的位置复用

将本用例会遇到的偶发弹窗、全屏广告和可退出登录页统一写进类属性 `watcher` 列表。每条规则包含**识别条件**和**命中后的动作**。条件来自现场观察到的 `text`、`description` 或其正则形式 `text_regex`、`description_regex`。

| 现场处理方式 | watcher 中的写法 |
| --- | --- |
| 点击识别到的按钮 | `{"text": "跳过", "action": {"type": "click"}}` |
| 看标题识别遮挡，点击另一个按钮 | `{"text": "添加到主屏幕", "action": {"type": "click", "target": {"text": "取消"}}}`。目标也可用 `description` 或 `resourceId`。 |
| 命中登录页后按系统返回 | `{"text": "一键登录", "action": {"type": "back"}}` |
| 命中特定遮挡后在截图中找叉号并点击 | `{"text": "登录后，体验完整功能", "action": {"type": "cv"}}`。 |

调用处传 `watcher=self.watcher`。参数 `cv=True` 启用 watcher 未命中时的截图检测兜底。规则内的 `action.type="cv"` 则在该规则命中时触发，即使关闭兜底也可独立使用。选择 CV 要有现场看见叉号的依据，单凭轨迹中的坐标无法辨认关闭方式。

已有可靠的目标页面特征时，优先把共享 watcher 传给 `wait_ui` 或 `wait_activity`。如果底层控件在遮挡下仍能查到，等待可能提前成功，应在要操作底层页面之前调用 `handle`。只有确实存在延迟或连续遮挡时才用 `handle_continuously`。偶发界面可以不出现，验证主流程是否到达目标时应检查目标页面。

### 哪些动作需要采集 Trace

对最终写进脚本的每个设备动作，按下表判断是否需要采集。根据动作所在界面、操作目的和实际落点选择类型，同一次动作只归入一种类型。确定采集范围后再按类型编号。

| 需要采集的动作 | Trace 类型 |
| --- | --- |
| 启动应用 | `AppLaunch` |
| 退出应用或返回系统桌面 | `AppExit` |
| 点击引起目标 Activity 切换 | `AppClick` |
| 应用内滑动，或在多任务界面滑动浏览任务卡片 | `AppSwipe` |
| 打开系统多任务界面 | `MultiTask` |
| 普通桌面滑动，如翻页或打开资源库 | `HomeSlide` |
| 进入负一屏、退出负一屏 | `Hiboard` |
| 桌面手势唤起系统搜索 | `PullToSearch` |

逐个核对主流程中打开和退出页面的点击。例如“从相册选择”从主界面进入相册，应采一条 `AppClick`。若点击关闭后首次 Activity 仍是相册，结合后续可操作的控件及 Activity 判断切换是否延迟上报。能确认关闭导致退出时，Trace 包住关闭动作；同一次切换只归因一次。同一 Activity 内切换标签本身无需采 `AppClick`。

**每个 Trace 只包含对应的被测动作和紧随其后的等待。** 前置准备、输入、页面验证、弹窗处理和无关点击均放在采集块外。连续同类滑动可共用一条，遇到导航、验证或循环换轮就分开。返回上一页的 back 不计作退出应用。

例如提交搜索前后 Activity 相同，先在采集块外提交并确认结果页，再单独测量滑动。若提交引起 Activity 切换，则给提交和它的等待单独采 AppClick，断言仍在块外。

```python
self.device.click(text="搜索")
time.sleep(2)
assert self.page_waiter.wait_ui(judge_elements={"text": ["综合", "magic9"]})
with self.tracer.collect(self.device.serial, "AppSwipe1", description="浏览搜索结果"):
    self.device.swipe(direction=Direction.UP, times=3)
    time.sleep(2)
```

Trace 名称由类型和序号组成，例如 `AppSwipe1`。在同一测试方法内，每种类型按实际采集顺序从 1 连续编号。进入和退出负一屏共用同一组 `Hiboard` 序号。循环内外接续编号，每次实际采集时递增。框架会另外添加用例名和外层运行轮次前缀。

### 用例结束时验证桌面

默认在业务步骤、验证和所有循环完成后收尾。如果还需返回桌面，用 `AppExitN` 采集返回动作。若流程末尾已有返回桌面的动作，复用该动作。在采集块外断言 `self.page_waiter.wait_activity(...)`，确认顶层 Activity 已切换到目标设备的系统桌面。用例明确要求停在其他页面时，按指定终态验证。

桌面 Activity 使用目标项目约定或已确认的 Launcher 完整类名。示例使用荣耀设备的桌面类名。

## 交付自查

- 对照每个动作的业务目的检查方法、Trace 类型和等待。桌面图标启动即使探索时用了 click，脚本也应使用 `self.device.start_app(app_name=图标名)`，放在 AppLaunchN 内等待 3 秒，不计入 AppClick。除非用户明确测试图标点击本身。
- 逐个核对打开和退出页面的点击与 Activity 变化。仅引起切换的业务点击采 AppClickN。逐个读回 collect 块，确认只有对应动作及等待，未夹带输入、断言或其他导航。核对编号、跨轮唯一性和普通动作后的 2 秒等待。
- 检查偶发遮挡是否条件处理，返回桌面有 AppExitN，桌面断言在采集块外。按用户指定终态调整。
