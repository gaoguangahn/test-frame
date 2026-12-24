# 弹窗识别

`PopupDetector` 只给出检测结果，由用例决定是否执行动作。动态模型可直接用[遮挡处理器](../models/dynamic/popup.md#页面验证与遮挡处理)。

## 按控件规则检测

### `detect_watcher` · 按控件规则识别遮挡

`detector.detect_watcher(device: u2.Device, watcher: list[dict] | None=None)`  [PopupDetector.detect_watcher](../../../src/exfw/aw/popup/popup.py#L17)

`device` 传底层 UIAutomator 对象。`watcher` 为[规则列表](../models/dynamic/popup.md#定义和复用-watcher)。只在返回 `"click"` 时使用坐标。`"back"` 表示返回，`"unknown"` 表示未识别。

```python
from exfw.aw.popup import PopupDetector

watcher = [{"text": "跳过", "action": {"type": "click"}}]
action, point = PopupDetector().detect_watcher(self.device.device, watcher=watcher)
if action == "click":
    self.device.click(point=point)
elif action == "back":
    self.device.back()
```

## 图像检测与组合检测

### `detect_image` · 从截图检测关闭叉号

`detector.detect_image(image: np.ndarray, scale_factor: float=1.0)`  [PopupDetector.detect_image](../../../src/exfw/aw/popup/popup.py#L30)

`detect_image` 在截图中找关闭叉号，返回 `(坐标或 None, 弹窗分数, 点击分数)`。`scale_factor` 表示图片相对原画面的缩放比例。

### `detect` · 先匹配规则再检查图片

`detector.detect(device: u2.Device, watcher: list[dict] | None=None, image: np.ndarray | None=None, scale_factor: float=1.0)`  [PopupDetector.detect](../../../src/exfw/aw/popup/popup.py#L44)

`detect` 优先检查规则，未识别且提供图片时再查叉号。返回格式同 `detect_watcher`。传原图时可写 `detector.detect(self.device.device, watcher=watcher, image=self.device.screenshot())`，其中 `detector = PopupDetector()`。
