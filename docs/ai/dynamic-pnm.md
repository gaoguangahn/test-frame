# 性能动态模型用例编码规范

性能动态模型用例使用 exfw。用例类继承 `DynamicCase`，通过框架注入的 `self.device`、`self.page_waiter`、`self.popup_handler` 和 `self.tracer` 完成设备操作、页面验证、遮挡处理和性能采集。

参照[脚本方法速查](capabilities.md)核对调用方式。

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

通常一个被测动作采一条。普通点击、输入、验证和偶发遮挡处理放在采集块外。同一段连续滑动可以共用一条 Trace；遇到验证、导航、条件处理或跨越循环轮次时分别采集。

Trace 名称由类型和序号组成，例如 `AppSwipe1`。在同一测试方法内，每种类型按实际采集顺序从 1 连续编号。进入和退出负一屏共用同一组 `Hiboard` 序号。循环内外接续编号，每次实际采集时递增。框架会另外添加用例名和外层运行轮次前缀。

### 用例结束时验证桌面

默认在业务步骤、验证和所有循环完成后收尾。如果还需返回桌面，用 `AppExitN` 采集返回动作。若流程末尾已有返回桌面的动作，复用该动作。在采集块外断言 `self.page_waiter.wait_activity(...)`，确认顶层 Activity 已切换到目标设备的系统桌面。用例明确要求停在其他页面时，按指定终态验证。

桌面 Activity 使用目标项目约定或已确认的 Launcher 完整类名。下例使用荣耀设备的桌面类名。

## 用例示例

假设用例要求启动阅读应用并验证书架出现。探索确认偶发登录页含“一键登录”，按返回即可继续。实际生成时用本次轨迹中的应用名、定位和识别特征。

```python
import time

from exfw.models.dynamic.base_case import DynamicCase


class TestReaderShelf(DynamicCase):
    watcher = [{"text": "一键登录", "action": {"type": "back"}}]

    def test_open_shelf(self):
        self.step("启动阅读应用")
        with self.tracer.collect(self.device.serial, "AppLaunch1", description="启动阅读应用"):
            self.device.start_app(app_name="阅读")
            time.sleep(3)

        self.step("验证书架出现")
        assert self.page_waiter.wait_ui(
            judge_elements={"text": "书架"}, watcher=self.watcher
        ), "启动后未看到书架"

        self.step("返回系统桌面")
        with self.tracer.collect(self.device.serial, "AppExit1", description="阅读应用返回桌面"):
            self.device.home(method="swipe")
            time.sleep(2)
        assert self.page_waiter.wait_activity(
            activity="com.hihonor.android.launcher.unihome.UniHomeLauncher", timeout=3
        ), "用例结束后未回到系统桌面"
```
