# 公共编码规范

## 通用原则

- `exfw.pytest_framework.plugin` 负责测试床、轮次、步骤与结果。`BaseTestCase` 提供日志、产物目录和轮次信息。`DeviceCase` 提供 `self.step()`、`self.devices` 和默认设备访问。通用设备入口 `self.device` 取 `main` 或唯一设备。动态模型必须有 `main`，业务动作通过 `self.device` 保留统计。
- 用例使用框架注入的设备和运行时能力。用例创建的采集进程、临时设置或测试数据由该用例负责收尾。业务用例按现有项目的 `tests/` 目录组织，可收集的脚本使用 `test_*.py`、`Test*` 和 `test_*`。
- 复用上级 `conftest.py`。单文件准备与恢复用类内或文件内的普通 `@pytest.fixture`，多文件复用放到最近的公共目录 `conftest.py`。测试方法按参数请求，`yield` 后清理。类内用 `self`，目录级函数 fixture 用 `request.instance` 访问当前用例，无需显式请求 `_inject_*` 或 `step_recorder`。
- 新测试套在顶层 `conftest.py` 注册 `exfw.pytest_framework.plugin`，动态套件按模型指南追加动态插件。子目录直接定义 fixture，不声明 `pytest_plugins`。
- 公共上下文提供 `self.run_config`、`self.testbed_name`、`self.output_dir`、`self.current_round`、`self.case_artifacts`、`self.test_logger`。通用和显示用 `self.step(description, **extra)` 记录业务步骤，例如 `self.step("进入搜索页", keyword="Magic9")`。
- **查询与等待**。仅动态主机默认提供 `self.page_waiter` 和 `self.popup_handler`。其他模型或辅助机按 `get_api` 的 `imports` 和 `setup` 为目标设备创建实例，辅助机查询加 `role="aux"`。区分页面特征与同一控件的联合定位，详见 [AW](../../../../src/exfw/aw/README.md#页面等待与遮挡)。
- **多机**。辅助机用 `self.devices["角色名"]`，已有的 `devices` 参数可沿用。接收端限时等待对端事件，各端分别清理。
- **定位与干扰**。按[定位原则](locators.md)选择最简单可靠的实现。一次性准备写入前置条件。仅对遇到或有可靠依据的偶发干扰在触发点做条件处理，避免无条件关闭或逐步检测。保留用例要求验证的弹窗。
- **断言与时序**。按需求和模型规定选择断言，探索时为决定下一步而做的观察无需逐项变成验证。预期不能由现场结果反推。连续动作按[动作衔接](#脚本中的动作衔接)处理，使用 MCP 结果时查[回执转换](#将探索回执写入脚本)。

交付前沿执行顺序核对参数单位、完整负载、定位、时序、干扰、断言和清理。特别检查同一步内的连续操作及循环换轮。

## 用例循环与套件轮次

动态模型正式多轮沿用 `execution.rounds`，调试跨轮用 `--exfw-rounds N`。通用和显示模型整套多轮用 `--exfw-rounds N`，需要独立重复整条用例时用 `@pytest.mark.exfw_repeat(N)`。同时启用时次数相乘。局部动作重复只循环对应步骤，保留每轮起点和最后一轮的终态。

## 保留失败现场

新写继承 `DeviceCase` 的用例时，先区分业务动作和清理。需求指定的返回桌面、退出和终态验证留在测试方法里。动态模型沿用其原有 Trace、终态和恢复规则。

仅为收尾而返回桌面、关闭应用或恢复设置时，优先复用现有 fixture 的清理。没有对应 fixture 时，测试方法可直接接收 pytest 的 `request`。例如已明确要求测试结束后清理回桌面，业务只检查显示设置中是否有亮度项：

```python
def test_brightness_entry(self, request):
    request.addfinalizer(self.device.home)
    self.device.start_intent("android.settings.DISPLAY_SETTINGS")
    assert self.device.find_element(text="亮度", timeout=5) is not None
```

传入回调本身，带参数时用 `functools.partial` 绑定设备和原值。回调在成功和失败时都会执行，后登记的先执行。只登记本次负责的清理，避免和 fixture 重复。启用 Debug 时，call 失败现场会在这些回调前采集。

方法内的 `finally` 和 `with` 会先于失败报告执行。必须立即复原的操作、文件句柄等局部资源仍就地清理。不要吞掉业务或清理异常。

## 脚本中的动作衔接

写脚本时，下一步操作或读值依赖上一步引起的界面变化，就给设备留出响应时间。探索时观察和决策消耗的时间，在脚本连续执行时会消失。用例指定的时序和模型专属规则优先，例如动态模型指南中的动作等待。

- 有可靠的就绪信号时，优先在下一步限时等到它，例如等待新页面独有的目标控件，再用返回的对象点击。超时应指出缺少的目标。若已有等待覆盖这段变化，直接复用。
- 只需等动效、滚动或焦点稳定，且缺少可靠信号时，可用 `time.sleep(1)` 短暂停顿，启动应用可先留 2～3 秒。按实际响应调整。网络加载、对端接听等耗时不定的结果要限时等对应状态。无需为每步增加页面断言。
- 例如滑动后按坐标点击，要等列表停稳再点。核对 `get_api` 中的手势组内间隔是否已覆盖需要的停顿。保留双击、连续手势和用例指定的快节奏。

## 将探索回执写入脚本

从回执 `element` 或 `find_elements` 详情中选能稳定识别目标的属性。保留字段来源，`description` 不能改成 `text`。同名时可联合使用同一节点的属性，例如 `self.device.click(resourceId="app:id/tab", description="收件箱")`。不要把父子节点的属性拼在一起。

`script_args.point` 仅换算实际落点。缺少可靠属性且位置稳定时可选用它。以 1080 × 2400 屏幕为例

| 阶段 | 写法 |
| --- | --- |
| MCP 探索 | `click` 传 `{"observation_id":"obs_2","point_1000":[750,250]}` |
| 动作回执 | `args.point` 是像素 `[810,600]`，`script_args.point` 是比例 `[0.75,0.25]` |
| Python 脚本 | `self.device.click(point=(0.75, 0.25))` |

交付前核对参数名和单位。按坐标点击、双击和长按用 `point`，坐标滑动和拖动用 `start`、`end`。将回执中的比例原样写为元组，不再除以 1000。禁止把 `point_1000` 等 MCP 字段传入 Python 方法，或只改参数名、保留千分值。没有 `script_args` 时按 AW 签名核对 `args` 及其单位。

多指、连续轨迹等操作按 `get_api` 返回的坐标规则换算。跨分辨率时按运行时屏幕或目标区域计算。

按目标模型指南把探索动作映射到脚本方法，避免直接拼接 `self.device.<action>`。例如同一次 `slide` 在通用模型可用 `self.device.slide(...)`，在动态模型中需根据所在页面选择对应的场景方法。设备序列号、MCP 调用、临时控件编号和千分坐标字段留在探索过程。输入内容从用户参数或运行时数据源取得。
