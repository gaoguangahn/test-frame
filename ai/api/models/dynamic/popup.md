# 动态模型的页面等待与遮挡

需要页面条件成立时用 `self.page_waiter`。只需尝试移除干扰时用 `self.popup_handler`。何时断言见[页面检查规则](../../../coding/models/dynamic/GUIDE.md#什么时候检查页面)。

## 页面验证与遮挡处理

等待时间和间隔均为正数，按秒传入。命中返回 `True`，超时返回 `False`。连续两次未满足时尝试处理干扰。底层目标已可见时可能直接成功，不能据此判断遮挡已消失。

### `wait_ui` · 等待控件出现

`self.page_waiter.wait_ui(judge_elements: dict, *, timeout: float=5.0, interval: float=1.0, watcher: list[dict[str, Any]] | None=None, cv: bool=False) -> bool`  [PopupWaiter.wait_ui](../../../../src/exfw/models/dynamic/services/page_verify.py#L69)

传非空 `judge_elements` 字典，字段见 [check_page_elements](../../aw/device/ui.md#页面检查与原始数据)。只在目标必须出现时断言返回值。

```python
assert self.page_waiter.wait_ui(
    judge_elements={"text": "搜索结果"}, watcher=self.watcher, timeout=8
), "搜索结果页未出现"
```

### `wait_activity` · 等待目标

`self.page_waiter.wait_activity(activity: str, *, timeout: float=5.0, interval: float=1.0, watcher: list[dict[str, Any]] | None=None, cv: bool=False) -> bool`  [PopupWaiter.wait_activity](../../../../src/exfw/models/dynamic/services/page_verify.py#L34)

Activity 将 `activity` 与当前顶层 Activity 完整类名做精确匹配。例 `self.page_waiter.wait_activity(expected_activity, watcher=self.watcher)`。

### `wait_template` · 等待图片模板

`self.page_waiter.wait_template(template_path: str, *, timeout: float=5.0, interval: float=1.0, score_threshold: float=0.7, watcher: list[dict[str, Any]] | None=None, cv: bool=False) -> bool`  [PopupWaiter.wait_template](../../../../src/exfw/models/dynamic/services/page_verify.py#L104)

传本地模板路径，`score_threshold` 控制匹配门槛。图片必须可读且宽高均至少 4 像素。

## 偶发干扰

### `handle` · 单次处理遮挡

`self.popup_handler.handle(watcher: list[dict[str, Any]] | None=None, cv: bool=False) -> bool`  [DynamicPopupHandler.handle](../../../../src/exfw/models/dynamic/services/popup_handler.py#L23)

在当前画面尝试一次，执行了处理动作返回 `True`。偶发遮挡可以缺席，无需断言返回值。

```python
self.popup_handler.handle(watcher=self.watcher, cv=False)
```

### `handle_continuously` · 持续处理遮挡

`self.popup_handler.handle_continuously(watcher: list[dict[str, Any]] | None=None, cv: bool=False, *, timeout: float=5.0, interval: float=0.5) -> int`  [DynamicPopupHandler.handle_continuously](../../../../src/exfw/models/dynamic/services/popup_handler.py#L53)

在整个窗口内重复尝试，返回执行处理的次数。`timeout` 和 `interval` 为正秒数。适合延迟或连续出现的遮挡，例如 `self.popup_handler.handle_continuously(watcher=self.watcher, timeout=3)`。

## 定义和复用 watcher

将本用例会遇到的偶发弹窗、全屏广告和可退出登录页统一写进类属性 `watcher` 列表。每条规则包含**识别条件**和**命中后的动作**。条件来自现场观察到的 `text`、`description` 或其正则形式 `text_regex`、`description_regex`。

| 现场处理方式 | watcher 中的写法 |
| --- | --- |
| 点击识别到的按钮 | `{"text": "跳过", "action": {"type": "click"}}` |
| 看标题识别遮挡，点击另一个按钮 | `{"text": "添加到主屏幕", "action": {"type": "click", "target": {"text": "取消"}}}`。目标也可用 `description` 或 `resourceId`。 |
| 命中登录页后按系统返回 | `{"text": "一键登录", "action": {"type": "back"}}` |

调用处传 `watcher=self.watcher`。对现场已确认需要用叉号识别的遮挡，可用 `cv=True` 开启截图兜底。当前 watcher 检测器只产出点击或返回动作，规则内的 `action.type="cv"` 无法单独触发图像处理。

例如在测试类中定义 `watcher = [{"text": "跳过", "action": {"type": "click"}}]`。等待与主动处理共用同一份列表。
