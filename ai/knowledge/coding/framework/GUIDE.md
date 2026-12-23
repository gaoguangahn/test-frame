# EXFW 公共能力

先核对目标模型的基类和 fixture 实际注入的对象。基类和方法定义是签名、默认值、返回值与异常的依据。可先用下表定位源码。

- `exfw.pytest_framework.plugin` 负责测试床、轮次、步骤与结果。`BaseTestCase` 提供日志、产物目录和轮次信息。`DeviceCase` 增加 `self.step()` 和设备上下文，`self.device` 取 `main` 或唯一设备，多机时也可按角色通过 `self.devices` 访问。
- 用例使用框架注入的设备和运行时能力。用例创建的采集进程、临时设置或测试数据由该用例负责收尾。业务用例按现有项目的 `tests/` 目录组织，可收集的脚本使用 `test_*.py`、`Test*` 和 `test_*`。
- 新增业务用例时复用测试套的插件配置。全新检出时按[项目 README](../../../../README.md#运行第一条设备用例)创建测试套入口，再按模型指南补充专属插件。选择节点、试跑和排查结果见[执行指南](../../../guides/execution.md)。

| 需求 | 源码入口 | 注意事项 |
| --- | --- | --- |
| 设备操作、导航、应用、系统状态 | [设备驱动](../../../../src/exfw/aw/device/android/driver.py) 中的 `AdbDriver` | 常用 self.device.click、find_element、slide、start_pkg。替换聚焦框用 replace_focused_text，指定输入框时用 set_text(text, obj=...)。stop_app 要求包名。 |
| 滑动及坐标 | [手势](../../../../src/exfw/aw/device/android/capabilities/gestures.py)、[设备类型](../../../../src/exfw/aw/device/types.py) | Direction 表示手指移动方向。连续滑动传 times，interval 为秒。 |
| UI、模板等待 | [公共等待器](../../../../src/exfw/aw/verify/common_verify.py) 中的 `CommonWaiter` | 可按需构造 CommonWaiter(self.device)，等待返回布尔值，需要验证时写 assert。 |
| 遮挡识别 | [弹窗与图像识别](../../../../src/exfw/aw/popup) | 识别与处理是不同动作，先查看模型策略。 |
| 日志 | [日志采集](../../../../src/exfw/aw/logcat) | 检查模型是否已经采集。只读取本次触发后的数据，区分采集失败和未匹配，不随意清空系统日志。 |
| 采集、键盘 | [Trace](../../../../src/exfw/aw/trace)、[键盘](../../../../src/exfw/aw/keyboard) | 先检查模型插件、资源和注入对象。 |
| 运行期 AI | [运行期 AI](../../../../src/exfw/aw/ai/README.md) | 仅用户明确需要在脚本运行中使用 AI 时考虑。与开发时的 MCP 探索相互独立。 |

## 结构化控件查询

- 唯一目标直接用 `self.device.click(text=...)` 等选择器。需要等待或实时对象时用 `find_element(..., timeout=...)`，未找到返回 `None`，多匹配默认操作首项。输入仍用实时对象。
- 批量查同类控件用 `self.device.find_elements(resourceId="android:id/title")` 等带条件查询。UIAutomator 在设备端筛选，一次返回匹配项 `list[UiElement]`，未找到返回空列表。不等待、不拉取 XML，结果没有父子关系。尽量缩小匹配范围。
- 需要父子关系、整页枚举或同一画面的多组查询时用 `tree = self.device.get_ui_tree()`，只取一次 XML，返回的 `UiNode` 在 `UiElement` 基础上提供层级。默认 `compressed=False`。树和节点均可调用 `find(...)` 取首个匹配或 `None`，`find_all(...)` 取全部匹配。节点查询仅搜索后代。用 `parent` 取直接父节点，`children` 取直接子节点。层级按实际页面确认。
- 两种查询的多个条件取交集。支持 `text`、`description`、`resourceId`、`className`、`textContains`、`descriptionContains`、`textMatches`、`descriptionMatches`（正则全匹配）及布尔条件 `clickable`、`enabled`、`checkable`、`checked`、`selected`、`scrollable`。节点属性用 `text`、`description`、`resource_id`、`class_name` 和上述布尔字段。
- `bounds` 为屏幕内的像素边界，`width`、`height`、`center` 为尺寸和中心点。无可见范围的容器不能点击。单击、双击、长按均可传 `obj=element` 或 `obj=node`。翻页、滚动、布局或状态变化后重新取树，禁止复用旧坐标。
- 普通用例不自行解析 XML 或用正则计算中心。保存原始 XML 产物时才直接调用 `dump_ui_hierarchy()`。

例如已确认标题的直接父容器就是设置行，且需求要求关闭自动亮度时，先按行区分同类开关。

```python
tree = self.device.get_ui_tree()
titles = tree.find_all(text="自动亮度")
assert len(titles) == 1, "自动亮度标题缺失或不唯一"
row = titles[0].parent
assert row is not None, "缺少自动亮度所在行"
switches = row.find_all(className="android.widget.Switch", checkable=True)
assert len(switches) == 1, "该行开关缺失或不唯一"
switch = switches[0]
if switch.checked:
    self.device.click(obj=switch)
```

## 将探索回执写入脚本

MCP 请求和 Python 方法的参数不同。生成脚本优先使用动作回执的 `script_args`。例如在 1080 × 2400 屏幕上点击同一点：

| 阶段 | 写法 |
| --- | --- |
| MCP 探索 | `click` 传 `{"observation_id":"obs_2","point_1000":[750,250]}` |
| 动作回执 | `args.point` 是像素 `[810,600]`，`script_args.point` 是比例 `[0.75,0.25]` |
| Python 脚本 | `self.device.click(point=(0.75, 0.25))` |

交付前核对参数名和单位。点击、双击和长按用 `point`，坐标滑动和拖动用 `start`、`end`。将回执中的比例原样写为元组，不再除以 1000。禁止把 `point_1000` 等 MCP 字段传入 Python 方法，或只改参数名、保留千分值。没有 `script_args` 时按 AW 签名核对 `args` 及其单位。

`touch_path`、`multi_touch`、`pinch_in` 和 `pinch_out` 的 AW 坐标与半径使用像素。跨分辨率回放时按运行时屏幕或目标区域计算，避免直接照搬探索设备的像素值。

按目标模型指南把探索动作映射到脚本方法，避免直接拼接 `self.device.<action>`。例如同一次 `slide` 在通用模型可用 `self.device.slide(...)`，在动态模型中需根据所在页面选择对应的场景方法。设备序列号、MCP 调用、临时控件编号和千分坐标字段留在探索过程。输入内容从用户参数或运行时数据源取得。
