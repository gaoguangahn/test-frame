# Android 界面适配巡检

在巡检用例目录的 `conftest.py` 加载以下插件，并准备 AI 模型配置。同类应用可以共用类上的 `inspection_goals`，每个测试方法指定一个应用。[AI 模型配置](../../agent/README.md)

```python
pytest_plugins = ["exfw.pytest_framework.plugin", "exfw.models.ui_adaptation.plugin"]
```

```python
from exfw.models.ui_adaptation import UiAdaptationCase


class TestNews(UiAdaptationCase):
    inspection_goals = (
        "遍历各一级导航，每页最多看 5 个二级标签，含默认标签。",
        "任选一种登录方式，看到登录表单即可，已登录则跳过。",
        "打开一篇帖子，查看详情、评论输入框和分享面板。",
    )

    def test_toutiao(self):
        self.inspect_app(
            "com.ss.android.article.news",
            notes="一级导航在首页底部，二级标签通常在页面顶部。",
        )
```

```bash
uv run python -m pytest tests/ui_adaptation --testbed lab_a
```

巡检启动一次应用，按顺序从当前页面探索各目标。每个目标有独立的模型调用次数和时间预算，收到应用说明、此前目标的摘要以及最新界面。目标受阻时记录原因并继续，应用启动失败或无法开始下一次观察时按用例异常处理。目标状态表示探索完成情况，可结合截图判断布局。

`inspection_goals` 用自然语言描述要做的事，根据需要补充抽样数量、必看的状态和结束条件。探索提示词负责引导模型根据观察选择入口、顺序和工具参数，并处理加载、弹窗和收尾。`notes` 提供单个应用特有的入口、名称等线索。

用例目录 `<输出目录>/<测试床>/round_001/<case_id>/` 内的 `exploration.json` 按目标保存状态、摘要、工具执行记录和观察。初始页面和后续观察会自动留图，索引中的相对路径指向 `screens/goal_001/obs_1.jpg` 等截图。归档使用质量 90 的 JPEG，长边最多 1440 像素，`screen_size` 记录设备原始尺寸。重复使用同一个输出目录时，以最新的 `exploration.json` 为截图索引。

## 截图审核

启动巡检时加 `--ui-review`，本次运行的巡检用例都会开启在线审核。默认关闭，也可以给单条用例的 `inspect_app` 传 `review=True`。

在线审核和单独抽查都从 `review/review_model.ini` 读取支持图片输入的模型。首次使用时在该目录创建本地 INI，直接填写地址和 Key。可选的 `extra_body` 用于传入服务商请求参数。更改 `[models]` 下的 `default` 可切换默认审核模型。

```ini
[models]
default = vision

[vision]
base_url = https://your-model-gateway.example/v1
model = your-vision-model
api_key = YOUR_API_KEY
```

```bash
uv run python -m pytest tests/ui_adaptation --testbed lab_a --ui-review
```

每个用例有一个后台审核线程，按归档顺序处理截图。每张图与同一目标内此前所有送审代表图比较控件。包名、Activity 和屏幕尺寸一致，且控件交集占并集的比例超过 94% 时跳过审核，只记录截图路径和 `duplicate_of`。每组重复图的审核结论记在代表图上。没有匹配项或缺少控件数据时，单独发起一次模型请求。

对比使用截图索引里的 `controls` 摘要，包含最多 40 个控件的类型、标签、状态等信息，忽略临时编号与控件顺序。

每张截图都归档。`exploration.json` 的 `controls_changed` 表示同一目标内与上一张归档截图相比控件摘要是否有变化。首张图或任一控件树不可用时为 `null`。用例返回前等待队列处理完。

送审图片长边最多 1440 像素，符合尺寸的归档 JPEG 直接发送。结果逐张写入用例目录的 `visual_review.json`，`image` 是相对截图路径。`verdict` 使用 `issue`（明确异常）、`suspected`（疑似异常）和 `ok`（未发现异常），前两类带中文 `reason`。审核失败的条目带 `error`，可选图重审。[审核规则](review/rules.md)

### 事后审核

测试结束后，可传入任务、测试床、轮次或单个用例目录。命令按各用例的 `exploration.json` 读取截图，共用在线审核的控件摘要去重规则，在对应的用例目录生成同格式的 `visual_review.json`。终端会打印当前用例、截图进度和重复跳过数量。默认跳过已有报告的用例，加 `--overwrite` 可重审。

也可以直接修改 `review/task.py` 顶部的 `REVIEW_PATHS`。填一个任务目录就生成报告，填一张或多张图片就逐张审核并在终端打印 JSON。此时运行命令无需附带路径，整任务重审可设置 `OVERWRITE = True`。

```bash
uv run python -m exfw.models.ui_adaptation.review.task
```

Python 中可以用 `review_task(task_dir)` 返回本次生成的报告路径。单独抽查几张图时可调用 `review_images()`，按输入顺序返回审核结果。

```python
from exfw.models.ui_adaptation.review import review_images
from exfw.models.ui_adaptation.review.task import review_task

reports = review_task("outputs/lab_a")
results = review_images(["screens/goal_001/obs_1.jpg", "screens/goal_002/obs_3.jpg"])
```
