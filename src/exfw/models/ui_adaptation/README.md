# Android 界面适配巡检

在巡检用例目录的 `conftest.py` 加载以下插件，并准备 AI 模型配置。同类应用可共用类上的 `inspection_goals`，每个测试方法指定一个应用。[AI 模型配置](../../aw/ai/configuration.md)

```python
pytest_plugins = ["exfw.pytest_framework.plugin"]
```

```python
from exfw.models.ui_adaptation import UiAdaptationCase


class TestVideo(UiAdaptationCase):
    inspection_goals = (
        "抽看一条视频，体验可见的评论输入和分享面板。",
        "打开拍摄预览，试一种滤镜或特效。",
    )

    def test_douyin(self):
        self.inspect_app(
            "com.ss.android.ugc.aweme",
            goals=(
                "从推荐流抽看一条视频，打开评论输入框。评论到键盘弹出即可。",
                "从底部加号进入拍摄预览，试一个滤镜。",
            ),
        )
```

```bash
uv run python -m pytest tests/ui_adaptation --testbed lab_a
```

本地用例放在 `tests/ui_adaptation/`，每种类型对应一个文件和一个测试类。同类应用可调用 `self.inspect_app(package)` 复用类上的目标，也可以传 `goals=(...)` 指定该 App 的完整任务。一项任务的入口线索、操作边界和可选分支直接写进该 goal。例如，只跑新闻阅读类的百度用例：

```bash
uv run python -m pytest tests/ui_adaptation/test_news.py::TestNews::test_baidu --testbed lab_a
```

一次 `inspect_app()` 启动一次应用，并按给定顺序把各 goal 交给设备 AI 的通用 `explore()`。每项从设备当前页面开始，有自己的探索循环。模型根据画面选择具体操作，已确认的覆盖可供下一项复用。一个 goal 返回受阻时，后面的 goal 继续执行。

`inspect_app()` 返回按目标顺序排列的 `AgentResult` 列表。默认每个目标最多 100 次模型调用和 180 秒，`max_turns` 和 `timeout` 可在方法调用时调整。

达到设备 AI 配置的摘要间隔时（默认 8 轮工具调用），模型压缩本目标的观察和进度。下一段从同一个 goal、累计摘要和最新观察继续。摘要调用计入该目标预算，记录为 `kind: summary`。

框架强制停止某项目标时，额外请求一次该目标的收尾摘要，单独设置 15 秒请求超时，记录为 `kind: final_summary`。摘要请求失败时保留已有的累计摘要和后续工具记录。停止原因记录在 `stop_reason`。

用例目录 `<输出目录>/<测试床>/round_001/<case_id>/` 内的 `exploration.json` 在 `goals` 中保存各项状态、摘要、工具执行记录和观察。初始页面和后续观察自动采集截图，在用例目录暂存。模型通过下一次工具调用的 `observation_label` 标记最新观察，结束时可通过 `finish` 标记最后一张。

用例结束时，有效图移入 `screens/`，无效图和重复图移入 `invalid_screens/`，两个目录各自连续编号。每条观察的 `screenshot` 指向实际图片，`model_label` 记录模型判定，`screenshot_status` 和 `screenshot_reason` 记录最终归档结果。自动判重的 `duplicate_of` 指向代表图。截图失败记为 `screenshot_error`。

同一目标内，模型标记无效的截图直接移入无效目录，完全相同的图片只保留一张有效代表图。模型标记有效时，保留控件相似但画面不同的截图。模型标记不确定或缺少标记时，沿用控件去重。包名、Activity 和屏幕尺寸一致，且控件交集占并集的比例超过 94% 时判为重复。比较使用最多 40 个控件的摘要，忽略临时编号与控件顺序。

归档使用质量 90 的 JPEG，长边最多 1440 像素，`screen_size` 记录设备原始尺寸。`controls_changed` 表示与同一目标上一张成功采集的截图相比控件摘要是否有变化。首张图或任一控件树不可用时为 `null`。

## 事后截图审核

将用例的 `screens/` 文件夹交给支持读图和写文件的 Agent，并指定本项目的 [截图审核 Skill](review/SKILL.md)。例如：“按 `src/exfw/models/ui_adaptation/review/SKILL.md` 审核这个 `screens/` 文件夹。” Agent 逐图选择适用场景，结合通用规则判定，默认在图片目录生成 `issues.json`。报告收录明确异常图片的相对路径和中文原因。
