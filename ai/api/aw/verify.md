# 等待页面条件

通用和显示用例通过 `CommonWaiter(self.device)` 轮询。动态模型使用[自带的页面等待](../models/dynamic/popup.md#页面验证与遮挡处理)。

两种等待均返回布尔值，命中为 `True`，超时为 `False`。`timeout` 和 `interval` 均为正数，单位秒。可传无参回调 `on_failed` 在未命中时处理干扰，回调的返回值不参与判定。只有用例要求条件成立时才断言。

### `wait_ui` · 等待控件出现

`waiter.wait_ui(judge_elements: dict, *, timeout: float=5.0, interval: float=1.0, on_failed: VerifyFailedHandler | None=None) -> bool`  [CommonWaiter.wait_ui](../../../src/exfw/aw/verify/common_verify.py#L30)

`judge_elements` 为非空字典，字段同 [check_page_elements](device/ui.md#页面检查与原始数据)。列表中每项都要出现，多个条件可由不同节点满足。

```python
from exfw.aw.verify.common_verify import CommonWaiter

waiter = CommonWaiter(self.device)
assert waiter.wait_ui({"text": "显示和亮度"}, timeout=5), "显示设置未出现"
```

### `wait_template` · 等待图片模板出现

`waiter.wait_template(template_path: str, *, timeout: float=5, interval: float=1, score_threshold: float=0.7, on_failed: VerifyFailedHandler | None=None) -> bool`  [CommonWaiter.wait_template](../../../src/exfw/aw/verify/common_verify.py#L59)

`template_path` 传已有本地图片路径，`score_threshold` 控制匹配门槛。文件无效或尺寸过小会报错。例 `waiter.wait_template(template_path, timeout=8, score_threshold=0.8)`。
