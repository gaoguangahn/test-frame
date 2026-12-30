---
name: dynamic
description: 采集应用启动、退出、点击和滑动等场景的性能数据。
base_class: DynamicCase
aux_device: 'self.devices["角色名"]'
bindings:
  DeviceCase: self
  DynamicCase: self
  DynamicReplayCase: self
  DynamicDevice: self.device
  DynamicLauncherMixin: self.device
  DynamicScenarioMixin: self.device
  ActionStatsRecorder: self.action_stats
  DynamicTraceCollector: self.tracer
  TraceCollector: self.tracer
  PageWaiter: self.page_waiter
  PopupHandler: self.popup_handler
replace:
  AdbDriver.slide:
    - DynamicScenarioMixin.swipe
    - DynamicScenarioMixin.home_slide
    - DynamicScenarioMixin.hiboard_slide
    - DynamicScenarioMixin.home_search_slide
  TraceCollector.collect:
    - DynamicTraceCollector.collect
  TraceCollector.start_trace:
    - DynamicTraceCollector.start_trace
  TraceCollector.stop_trace:
    - DynamicTraceCollector.stop_trace
---

# 性能动态模型用例指南

用例继承 `DynamicCase`。测试床需要 `main`，可另配辅助设备。`self.device` 是每条用例独立的主机 `DynamicDevice`，`self.page_waiter` 和 `self.popup_handler` 均绑定这个包装器。辅助机用 `self.devices["辅助角色名"]`，保留已有的 pytest 参数写法 `devices["辅助角色名"]`。性能采集只针对 `main`。

测试套顶层 `conftest.py` 统一注册 `exfw.pytest_framework.plugin` 和 `exfw.models.dynamic.dynamic_pytest.plugin`，子目录直接定义业务 fixture。

## 编写用例

| 读取条件 | 规范 |
| --- | --- |
| 编写或修改动态模型用例时必读 | [Trace 与动作等待](trace.md) |
| 选主机动作和模型专属方法 | `search_api` / `get_api` 查询模型方法，等待与遮挡见[公共 AW](../../aw/README.md#页面等待与遮挡) |
| 需要参考脚本结构 | [启动与偶发登录](examples/reader_shelf.py) · [循环滑动](examples/scroll_loop.py) |


- 保留业务路径、往返顺序、全部次数与时序，按业务意图组织步骤、循环、断言及收尾。文件、类和方法名体现应用与场景。用 `self.step()` 标记业务阶段，不按每次动作、滑动换向或循环迭代拆 step；相邻阶段之间留空行。
- 启动和滑动按下文“入口与统计”选择主机入口，保留统计。默认按桌面图标启动。明确要求按包启动或测试图标点击本身时，保留指定方式。

批量筛选控件时，用 `search_api` / `get_api` 查询控件方法，在 Trace 外确定目标，再用 `self.device.click(obj=target)` 执行动作并采集。避免在高频轮询中反复取整棵树。

## 什么时候检查页面

动态模型以采集指定场景的性能数据为目标。普通动作按[等待规则](trace.md#动作后的等待)衔接，不为拆 step 或 Trace 添加中间验证、截图，也不逐次检查 Activity 切换。

- **业务要求**。按用户指定的时机验证原始预期。验证开关时先确认对象存在，再读取 `obj.info["checked"]`。只能观察 UI 时，选能区分状态的特征。业务要求验证的弹窗必须保留。
- **采集前提**。仅当有具体风险表明后续操作在错误页面也会成功、导致采集对象错误时，在受影响的第一条 Trace 前确认一次。优先复用已有业务断言或能可靠暴露错误的必要操作。没有可靠区分依据时先补查，不拼凑无关控件。
- **偶发干扰**。只处理有证据且允许关闭的遮挡，保留业务要求验证的弹窗。主机操作使用注入的等待器和弹窗处理器，放在 Trace 外。
- **用例终态**。按[终态规则](trace.md#用例结束时验证桌面)在所有循环结束后检查一次，用户指定的终态优先。

用能区分目标状态的必要条件。Activity 可以确认窗口，窗口内不同标签和业务结果要看相应状态。多个页面特征可用一次 `wait_ui`，同一控件的联合条件用 `find_element`。

## 交付自查

保留已有业务断言。新增检查应能区分业务成败、确认采集对象或保障后续操作，避免重复等待。

核对路径、负载、关键时序、清理与采集范围。结合实际落点确认采集类型、分段时长和编号。

正式脚本保留完整业务负载和 Trace。整套轮次由框架调度，默认一轮，勿在用例内再套轮次循环。停采调试核对业务、动作统计及清理，采集完整性留给正式性能验证。

## 入口与统计

主机 `self.device` 是 `DynamicDevice`，没有模型扩展的公开能力转发给 AW。按包启动、点按、Home、控制中心和通知栏均通过 `self.device` 同名入口，避免从 `.ui`、`.apps`、`.navigation` 或底层 UIAutomator 绕过统计。图标启动用 `start_app`，内部翻页走 `home_slide`，无需补计数。应用或多任务卡片用 `swipe`，桌面翻页或上滑搜索用 `home_slide`，负一屏用 `hiboard_slide`，桌面下拉搜索用 `home_search_slide`；直接调用 `slide` 不记场景统计。

包装器仅在动作成功后计数：`swipe` 和 `home_slide` 按正整数 `times` 计数，其他值按一次；`home` 仅 `method="swipe"` 计一次；其他包装动作成功后各计一次。动作统计与 Trace 独立。辅助机动作不计入主机统计。主机点按、启动、导航和滑动走 `self.device`，避免通过原始驱动 `self.devices["main"]` 或 `devices["main"]` 绕过统计。

仅需要 replay 恢复能力时继承 `DynamicReplayCase`，普通动态用例继承 `DynamicCase`。
