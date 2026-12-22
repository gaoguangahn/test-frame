# 动态模型 Trace 与动作等待

## 哪些动作需要采集 Trace

对最终写进脚本的每个设备动作，按下表判断是否需要采集。使用 `with self.tracer.collect(self.device.serial, name, description="动作说明")`。根据动作所在界面、操作目的和实际落点选择类型，同一次动作只归入一种类型。确定采集范围后再按类型编号。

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

按桌面图标启动应用属于 `AppLaunch`，即使探索时点击了图标也仍按启动采集。逐个核对主流程中打开和退出页面的点击。例如“从相册选择”从主界面进入相册，应采一条 `AppClick`。若点击关闭后首次 Activity 仍是相册，结合后续可操作的控件及 Activity 判断切换是否延迟上报。能确认关闭导致退出时，Trace 包住关闭动作。同一次切换只归因一次。同一 Activity 内切换标签本身无需采 `AppClick`。

**每个 Trace 只包含对应的被测动作和紧随其后的等待。** 前置准备、输入、页面验证、弹窗处理和无关点击均放在采集块外。连续同类滑动可共用一条，遇到导航、验证或循环换轮就分开。返回上一页的 back 不计作退出应用。

例如首页点击搜索框从 A 进入 B，点击及等待采 `AppClick1`。在 B 内提交搜索后仍为 B，提交不采点击 Trace，用关键词和结果页特征确认落点。若提交进入 C，再单独采 `AppClick2`。断言均放在采集块外。

```python
self.device.click(text="搜索")
time.sleep(2)
assert self.page_waiter.wait_ui(judge_elements={"text": ["综合", "magic9"]})
with self.tracer.collect(self.device.serial, "AppSwipe1", description="浏览搜索结果"):
    self.device.swipe(direction=Direction.UP, times=3)
    time.sleep(2)
```

Trace 名称由类型和序号组成，例如 `AppSwipe1`。在同一测试方法内，每种类型按实际采集顺序从 1 连续编号。进入和退出负一屏共用同一组 `Hiboard` 序号。循环内外接续编号，每次实际采集时递增。框架会另外添加用例名和外层运行轮次前缀。

## 用例结束时验证桌面

默认在业务步骤、验证和所有循环完成后收尾。如果还需返回桌面，用 `AppExitN` 采集返回动作。若流程末尾已有返回桌面的动作，复用该动作。在采集块外断言 `self.page_waiter.wait_activity(...)`，确认顶层 Activity 已切换到目标设备的系统桌面。用例明确要求停在其他页面时，按指定终态验证。

桌面 Activity 使用目标项目约定或已确认的 Launcher 完整类名。示例使用荣耀设备的桌面类名。

## 动作后的等待

应用启动后默认 `time.sleep(3)`。点击、输入、导航、滑动等普通设备操作后默认 `time.sleep(2)`，给界面动效和设备响应留出时间，再开始下一步。采集 Trace 的动作，将这段等待紧跟在动作之后，写在同一个 `with self.tracer.collect(...)` 块内，覆盖动作后的动效。页面断言写在采集块外。

同一段间隔只等待一次。用例已指定时长时按指定值执行。例如连续滑动间隔 3 秒时传 `interval=3`，跨两次滑动调用的间隔也按 3 秒衔接；整组结束后再按普通动作收尾。显式等待、步骤说明和断言本身无需追加默认等待。
