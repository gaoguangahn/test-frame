# Android 界面适配巡检

在巡检用例目录的 `conftest.py` 加载以下插件，并准备 AI 模型配置。同类应用可以共用类上的 `inspection_goals`，每个测试方法指定一个应用。[AI 模型配置](../../aw/ai/configuration.md)

```python
pytest_plugins = ["exfw.pytest_framework.plugin"]
```

```python
from exfw.models.ui_adaptation import UiAdaptationCase


class TestVideo(UiAdaptationCase):
    inspection_goals = (
        "巡检短视频播放和互动，完成一次评论。",
    )

    def test_douyin(self):
        self.inspect_app(
            "com.ss.android.ugc.aweme",
            notes="评论只走到输入法弹出，不发送评论。",
        )
```

```bash
uv run python -m pytest tests/ui_adaptation --testbed lab_a
```

巡检启动一次应用，按顺序从当前页面探索各目标。当前目标决定遍历范围，页面规则在进入目标范围内的页面时触发。已确认的页面和操作可跨目标复用。命中明确的跳过条件时结束当前目标。应用启动失败或无法取得初始观察时按用例异常处理。

同一事项的操作要求按 **App 补充规则（`notes`）→ 当前 goal → 默认巡检规则** 的优先级处理。上例中，评论到输入法弹出即结束。视频支持点赞和分享时，仍各做一次，分享只选一个目的地。

`exploration/runner.py` 串联目标并组装每次探索的任务。跨 App 共用的抽样要求维护在 [默认巡检规则](exploration/rules.md)。`inspection_goals` 描述本次范围和具体要求，`notes` 补充该 App 的操作约束和入口线索。截图索引、归档和去重由 `artifacts/` 负责。

达到设备 AI 配置的摘要间隔时（默认 8 轮工具调用），模型用几句话合并已观察的界面、操作结果和受阻原因。段内请求只追加消息，下一段从原目标、巡检规则、累计摘要和最新一次工具观察继续。摘要调用计入本目标的轮数和超时预算，最后一次调用留给探索。每次摘要及其 token 用量在 `exploration.json` 对应目标的 `turns` 中标为 `kind: summary`。

模型调用 `finish` 时直接交接其摘要。框架强制停止探索时，额外请求一次交接摘要，给模型请求单独设置 15 秒超时。该请求在 `turns` 中标为 `kind: final_summary`。若摘要请求失败，交接已有的累计摘要和后续工具记录。目标的停止原因记录在 `stop_reason`，交给后续目标的是覆盖记录。

用例目录 `<输出目录>/<测试床>/round_001/<case_id>/` 内的 `exploration.json` 按目标保存状态、摘要、工具执行记录和观察。初始页面和后续观察自动采集截图，在本轮用例目录暂存。模型通过下一次工具调用的 `observation_label` 标记最新观察，结束时可通过 `finish` 标记最后一张。

用例结束时，有效图移入 `screens/`，无效图和重复图移入 `invalid_screens/`，两个目录各自连续编号。每条观察的 `screenshot` 指向实际图片，`model_label` 记录模型判定，`screenshot_status` 和 `screenshot_reason` 记录最终归档结果。自动判重的 `duplicate_of` 指向代表图。截图失败记为 `screenshot_error`。

同一目标内，模型标记无效的截图直接移入无效目录，完全相同的图片只保留一张有效代表图。模型标记有效时，保留控件相似但画面不同的截图。模型标记不确定或缺少标记时，沿用控件去重。包名、Activity 和屏幕尺寸一致，且控件交集占并集的比例超过 94% 时判为重复。比较使用最多 40 个控件的摘要，忽略临时编号与控件顺序。

归档使用质量 90 的 JPEG，长边最多 1440 像素，`screen_size` 记录设备原始尺寸。`controls_changed` 表示同一目标内与上一张成功采集的截图相比控件摘要是否有变化。首张图或任一控件树不可用时为 `null`。重复使用同一个输出目录时，`screens/` 顶层的编号图对应本次运行，旧版的 `goal_*` 子目录可用于回查历史截图。

## 事后截图审核

将用例的 `screens/` 文件夹交给支持读图和写文件的 Agent，并指定本项目的 [截图审核 Skill](review/SKILL.md)。例如：“按 `src/exfw/models/ui_adaptation/review/SKILL.md` 审核这个 `screens/` 文件夹。” Agent 逐图选择适用场景，结合通用规则判定，默认在图片目录生成 `issues.json`。报告收录明确异常图片的相对路径和中文原因。
