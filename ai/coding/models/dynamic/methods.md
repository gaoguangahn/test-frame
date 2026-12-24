# 性能动态模型方法

`DynamicDevice` 在公共驱动上提供以下场景动作。其他设备能力查[框架通用知识](../../framework/GUIDE.md)和驱动源码。采集类型和命名见 [Trace 规则](trace.md)。

| 场景 | 方法 |
| --- | --- |
| 找桌面图标并启动应用 | `start_app(app_name, max_pages=6)` 从桌面首页查找实际图标文字或描述，按需翻页。测试图标点击本身时保留点击动作。 |
| 应用内滑动 | `swipe(direction=Direction.UP, times=1, interval=1.0)`。从 `exfw.aw.device` 导入 `Direction`。也可传 `start` 和 `end`。 |
| 桌面滑动和负一屏 | `home_slide(...)` 支持方向或起止点。进出负一屏用 `hiboard_slide(direction=..., steps=10)`，方向按现场确认。 |
| 桌面搜索 | `home_search_slide()` 从桌面下滑打开搜索。实际入口是上滑时用 `home_slide(direction=Direction.UP)`。 |
| 系统键或手势 | `home()`、`back()` 和 `open_multitask()` 默认按键。需要测试系统手势时传 `method="swipe"`。 |
| 模拟键盘 | `self.keyboard_factory(self.device).input_text(...)`，核对用例旁的 `resources/keyboard/<device.model>/`。 |

唯一目标优先直接按属性点击。批量筛选用带条件的 `find_elements`，依赖层级时再取 `get_ui_tree()`。按[结构化控件查询](../../framework/GUIDE.md#结构化控件查询)在 Trace 外选好 `UiElement` 或 `UiNode`，紧接着用 `self.device.click(obj=target)` 等设备方法操作，保留动作统计。避免在高频轮询中反复获取整棵树。

## 页面验证与遮挡处理

| 方法 | 参数和返回值 |
| --- | --- |
| `self.page_waiter.wait_ui(judge_elements, ...)` | 传非空条件字典。支持 `text`、`textContains`、`description`、`descriptionContains`、`resourceId`、`resourceIdMatches`。各项分别检查存在性，列表中的每个值都须出现。满足条件返回 `True`，超时返回 `False`。 |
| `self.page_waiter.wait_activity(activity, ...)` | `activity` 是目标 Activity 的完整类名。匹配当前顶层 Activity 时返回 `True`，超时返回 `False`。 |
| `self.popup_handler.handle(watcher=None, cv=False)` | 在当前界面尝试处理一次，执行了处理动作返回 `True`。 |
| `self.popup_handler.handle_continuously(watcher=None, cv=False, *, timeout=5.0, interval=0.5)` | 在整个时间窗口内反复尝试，返回处理次数。适用于延迟出现或连续出现多个遮挡的场景。 |

两个等待方法均接受关键字参数 `timeout=5.0`、`interval=1.0`（秒）、`watcher=None` 和 `cv=False`。每轮先检查目标条件，连续两次未满足时尝试处理遮挡，再继续等待。

按[页面检查条件](GUIDE.md#什么时候检查页面)决定是否需要检查，再选方法。等待和遮挡处理都放在 Trace 块外。

- 只需尝试关闭已知干扰时，在可能受影响的操作前调用一次 `self.popup_handler.handle(watcher=self.watcher)`。偶发界面可以不出现，不断言处理返回值。仅有延迟或连续遮挡的依据时用 `handle_continuously`。
- 必须等到目标页面且可能有遮挡时，把 `watcher=self.watcher` 传给等待方法。目标 Activity 足以区分页面就用 `wait_activity`，同一 Activity 内的不同状态用 `wait_ui`。同一目的通常选一种，避免同时检查 Activity 和整排标签。
- 等待先检查目标，底层控件仍可见或 Activity 未变时可能直接成功，无法清除遮挡。这种情况用 `handle` 直接处理，避免为了触发 watcher 人为添加验证。
- 必须满足的条件超时后应明确失败。例子仅适用于需求明确要求验证书架出现，且“书架”能区分目标页面的场景。

```python
assert self.page_waiter.wait_ui(
    judge_elements={"text": "书架"}, watcher=self.watcher
), "启动后未看到书架"
```

## 定义和复用 watcher

将本用例会遇到的偶发弹窗、全屏广告和可退出登录页统一写进类属性 `watcher` 列表。每条规则包含**识别条件**和**命中后的动作**。条件来自现场观察到的 `text`、`description` 或其正则形式 `text_regex`、`description_regex`。

| 现场处理方式 | watcher 中的写法 |
| --- | --- |
| 点击识别到的按钮 | `{"text": "跳过", "action": {"type": "click"}}` |
| 看标题识别遮挡，点击另一个按钮 | `{"text": "添加到主屏幕", "action": {"type": "click", "target": {"text": "取消"}}}`。目标也可用 `description` 或 `resourceId`。 |
| 命中登录页后按系统返回 | `{"text": "一键登录", "action": {"type": "back"}}` |
| 命中特定遮挡后在截图中找叉号并点击 | `{"text": "登录后，体验完整功能", "action": {"type": "cv"}}`。 |

调用处传 `watcher=self.watcher`。参数 `cv=True` 启用 watcher 未命中时的截图检测兜底。规则内的 `action.type="cv"` 则在该规则命中时触发，即使关闭兜底也可独立使用。选择 CV 要有现场看见叉号的依据，单凭轨迹中的坐标无法辨认关闭方式。
