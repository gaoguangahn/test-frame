# 图像匹配与 OCR

仅在脚本运行时确实依赖图像识别的场景使用。探索已确认可用坐标时优先按[定位指南](../../guides/locators.md)直接编写点击。

## 模板匹配

- `image` 和 `template` 支持路径、图片字节或 OpenCV 数组。`threshold` 是最低匹配分数，`downscale` 是内部缩放比例。多尺度模式下 `match_score` 控制提前结束搜索。

### `load_template` · 读取模板图片

`TemplateMatchCapability.load_template(template_path: str | Path) -> np.ndarray`  [TemplateMatchCapability.load_template](../../../src/exfw/aw/cv/template_match.py#L31)

把电脑端图片文件加载为灰度数组。重复匹配同一模板时可复用该数组。

### `exists` · 判断模板是否出现

`TemplateMatchCapability.exists(*, image: ImageSource, template: ImageSource, threshold: float=0.45, downscale: float=0.7, match_score: float=0.95, multi_scale: bool=False) -> bool`  [TemplateMatchCapability.exists](../../../src/exfw/aw/cv/template_match.py#L44)

在 `image` 内查找 `template`，返回布尔值。只关心有无目标时使用，例如 `TemplateMatchCapability.exists(image=image, template=template)`。

### `locate` · 定位模板中心

`TemplateMatchCapability.locate(*, image: ImageSource, template: ImageSource, threshold: float=0.45, downscale: float=0.7, match_score: float=0.95, multi_scale: bool=False) -> dict[str, int | float | bool]`  [TemplateMatchCapability.locate](../../../src/exfw/aw/cv/template_match.py#L81)

- `locate` 返回字典，先检查 `found`，再读取 `center_x`、`center_y`。还可读取 `score`、`scale`、`template_width`、`template_height`。坐标相对输入图片，使用缩略图时按[截图尺寸](device/screen.md)换算。

```python
from exfw.aw.cv import TemplateMatchCapability

template = TemplateMatchCapability.load_template(template_path)
match = TemplateMatchCapability.locate(image=self.device.screenshot(), template=template)
assert match["found"], "未找到目标图案"
self.device.click(point=(match["center_x"], match["center_y"]))
```

## 文字识别

使用前确认测试环境允许向 OCR 服务发送截图。`image` 为 OpenCV 数组。`timeout` 单位秒。`scale_factor` 是输入图相对原画面的缩放比例，用于将坐标还原到设备原图。

### `recognize` · 识别全部文字

`OcrRecognizer.recognize(image: np.ndarray, *, scale_factor: float=1.0, timeout: float=10) -> list[OcrResult]`  [OcrRecognizer.recognize](../../../src/exfw/aw/cv/ocr.py#L43)

返回 `OcrResult` 列表，适合读取多处文本或比较候选。

### `locate_text` · 查找指定文字

`OcrRecognizer.locate_text(text: str, *, image: np.ndarray, scale_factor: float=1.0, match_mode: Literal['exact', 'contains']='exact', score_threshold: float=0.85, timeout: float=10) -> OcrResult | None`  [OcrRecognizer.locate_text](../../../src/exfw/aw/cv/ocr.py#L109)

`match_mode` 取 `exact` 或 `contains`，返回达到 `score_threshold` 的最高置信度匹配，未找到返回 `None`。

```python
from exfw.aw.cv.ocr import OcrRecognizer

result = OcrRecognizer.locate_text("下一步", image=self.device.screenshot())
assert result is not None, "未识别到下一步"
self.device.click(point=(round(result.center_x), round(result.center_y)))
```

### `center_x` · 文本中心横坐标

`result.center_x -> float`  [OcrResult.center_x](../../../src/exfw/aw/cv/ocr.py#L25)

识别区域中心的 x 值。已按输入缩放比例还原。

### `center_y` · 文本中心纵坐标

`result.center_y -> float`  [OcrResult.center_y](../../../src/exfw/aw/cv/ocr.py#L30)

识别区域中心的 y 值。配合 `center_x` 使用。
