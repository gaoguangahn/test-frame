# 控件查询、点击与输入

通过 `self.device` 操作。已知唯一目标直接点击。要读状态或区分多个结果时查询控件，只有依赖父子关系时才取整棵树。

## 单个控件与批量查找

### `find_element` · 等待单个控件

`self.device.find_element(*, text=None, textMatches=None, resourceId=None, description=None, descriptionMatches=None, className=None, timeout=1) -> u2.UiObject | None`  [AdbDriver.find_element](../../../../src/exfw/aw/device/android/driver.py#L116)

等待最多 `timeout` 秒。多个命中默认取首个，未命中返回 `None`。需要给指定输入框赋值时使用这个实时对象。

### `find_elements` · 批量查询当前控件

`self.device.find_elements(**conditions) -> list[UiElement]`  [AdbDriver.find_elements](../../../../src/exfw/aw/device/android/driver.py#L224)

在设备端按条件筛选，至少传一个条件。返回静态元素列表，无匹配时为空列表。适合按状态筛选，无需获取整棵树。

批量查询和树查询要求同一节点同时满足全部条件。

| 匹配方式 | 关键字 |
| --- | --- |
| 精确匹配 | `text`、`description`、`resourceId`、`className` |
| 包含或正则全匹配 | `textContains`、`descriptionContains`、`textMatches`、`descriptionMatches` |
| 布尔状态 | `clickable`、`enabled`、`checkable`、`checked`、`selected`、`scrollable` |

```python
buttons = self.device.find_elements(text="提交", enabled=True)
assert len(buttons) == 1, "可用的提交按钮缺失或不唯一"
self.device.click(obj=buttons[0])
```

### `get_ui_tree` · 获取页面控件树

`self.device.get_ui_tree(*, compressed: bool=False) -> UiTree`  [AdbDriver.get_ui_tree](../../../../src/exfw/aw/device/android/driver.py#L220)

返回当前界面的静态 `UiTree`。默认保留容器层级，`compressed=True` 可压缩层级。页面切换或滚动后重新获取。示例见[结构化控件查询](#结构化控件查询)。

## 点击、双击与长按

- **控件**　`obj` 接受实时对象、`UiElement` 或其子类 `UiNode`。后两者直接点击已选区域中心。
- **选择器**　只传签名中列出的字段。内部最多查找约 1 秒，不接受 `timeout`。未找到且没有备用点时抛出 `ElementNotFoundError`。
- **坐标**　`point=(x, y)` 可用屏幕像素或 `0 <= v < 1` 的比例。选择器未命中时才用同时传入的备用坐标。

### `click` · 单击目标

`self.device.click(*, obj: u2.UiObject | UiElement | None=None, point=None, text=None, textMatches=None, resourceId=None, description=None, descriptionMatches=None, className=None)`  [AdbDriver.click](../../../../src/exfw/aw/device/android/driver.py#L137)

例如 `self.device.click(text="确定")`。传入已选节点时直接点中心。方法执行成功只表示发出了点击，页面是否变化需根据任务判断。

只有坐标时，例如回执给出 `script_args.point=[0.75, 0.25]`，写 `self.device.click(point=(0.75, 0.25))`。`point_1000` 仅供 MCP 调用，见[回执转换](../../../coding/framework/GUIDE.md#将探索回执写入脚本)。

### `double_click` · 双击目标

`self.device.double_click(*, obj: u2.UiObject | UiElement | None=None, point=None, text=None, textMatches=None, resourceId=None, description=None, descriptionMatches=None, className=None, duration=0.1)`  [AdbDriver.double_click](../../../../src/exfw/aw/device/android/driver.py#L160)

在同一点连续点击两次。`duration` 是两次点击之间的秒数，例如 `self.device.double_click(point=(0.5, 0.4), duration=0.15)`。

### `long_click` · 长按目标

`self.device.long_click(*, obj: u2.UiObject | UiElement | None=None, point=None, text=None, textMatches=None, resourceId=None, description=None, descriptionMatches=None, className=None, duration=1.0)`  [AdbDriver.long_click](../../../../src/exfw/aw/device/android/driver.py#L185)

按住目标指定秒数再抬起，例如 `self.device.long_click(text="文件", duration=1.5)`。

## 文本与按键

### `replace_focused_text` · 替换当前输入框内容

`self.device.replace_focused_text(text: str) -> None`  [AdbDriver.replace_focused_text](../../../../src/exfw/aw/device/android/driver.py#L210)

确认输入框已有焦点后调用 `self.device.replace_focused_text("Magic9")`，用新字符串覆盖原内容。

### `set_text` · 向指定控件输入文本

`self.device.set_text(text: str, obj: u2.UiObject | None=None)`  [AdbDriver.set_text](../../../../src/exfw/aw/device/android/driver.py#L214)

`obj` 传 `find_element` 返回的实时对象。省略时，含中文文本通过聚焦框输入，其他文本走 ADB。需要整体替换时优先明确目标。

```python
field = self.device.find_element(className="android.widget.EditText", timeout=3)
assert field is not None, "搜索框未出现"
self.device.set_text("Magic9", obj=field)
```

### `press` · 发送按键

`self.device.press(key: str | int, meta: int | None=None)`  [AdbDriver.press](../../../../src/exfw/aw/device/android/driver.py#L113)

`key` 接受键名或 Android 数字键码。例 `self.device.press("enter")`。数字键码可配合 `meta` 修饰键掩码。

## 页面检查与原始数据

### `check_page_elements` · 即时检查页面元素

`self.device.check_page_elements(text=None, textContains=None, description=None, descriptionContains=None, resourceId=None, resourceIdMatches=None)`  [AdbDriver.check_page_elements](../../../../src/exfw/aw/device/android/driver.py#L231)

即时返回布尔值。传至少一个有效条件，值为字符串或字符串列表，各项可由不同节点满足。例 `self.device.check_page_elements(text=["显示", "亮度"])`。需要轮询时用 [CommonWaiter](../verify.md)。

### `dump_ui_hierarchy` · 导出原始层级

`self.device.dump_ui_hierarchy(*, compressed: bool=True) -> str`  [AdbDriver.dump_ui_hierarchy](../../../../src/exfw/aw/device/android/driver.py#L217)

返回 XML 字符串，默认压缩层级。需要留存原始数据时使用，脚本内筛选节点优先用 `get_ui_tree()`。

### `get_page_elements` · 读取扁平元素列表

`self.device.get_page_elements(light: bool=False)`  [AdbDriver.get_page_elements](../../../../src/exfw/aw/device/android/driver.py#L228)

每项包含 `text`、`desc`、`bounds`、`resourceId`。`light=True` 仅保留有文字或描述的节点，省略 `resourceId`。

## 结构化控件查询

树与节点均可调用以下方法。在节点上调用时只查其后代。筛选字段见[批量查找](#单个控件与批量查找)。

### `find` · 查找首个匹配节点

`tree.find(**conditions) -> UiNode | None`  [_Scope.find](../../../../src/exfw/aw/device/ui_tree.py#L43)

返回首个 `UiNode` 或 `None`，例如 `tree.find(text="自动亮度")`。有同名项时先缩小查询范围。

### `find_all` · 获取全部匹配节点

`tree.find_all(**conditions) -> list[UiNode]`  [_Scope.find_all](../../../../src/exfw/aw/device/ui_tree.py#L47)

返回节点列表。无参数时枚举查询范围内的节点。下例在标题所属行里寻找唯一的开关。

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

## 查询结果与节点属性

`UiElement` 和 `UiNode` 提供像素宽高与中心点。查询用 `resourceId` 和 `className`，读属性用 `resource_id` 和 `class_name`。还可读取 `text`、`description`、`bounds` 和布尔状态。只有树节点提供 `parent` 和 `children`。

### `width` · 元素宽度

`node.width -> int`  [UiElement.width](../../../../src/exfw/aw/device/ui_tree.py#L124)

元素可见区域的宽度，单位像素。

### `height` · 元素高度

`node.height -> int`  [UiElement.height](../../../../src/exfw/aw/device/ui_tree.py#L128)

元素可见区域的高度，单位像素。

### `center` · 元素中心点

`node.center -> tuple[int, int]`  [UiElement.center](../../../../src/exfw/aw/device/ui_tree.py#L132)

返回像素坐标 `(x, y)`。直接点击已有元素时可传 `click(obj=node)`，无需自行计算中心。

### `parent` · 直接父节点

`node.parent -> UiNode | None`  [UiNode.parent](../../../../src/exfw/aw/device/ui_tree.py#L156)

返回上一级容器，无父节点时为 `None`。

### `children` · 直接子节点

`node.children -> list[UiNode]`  [UiNode.children](../../../../src/exfw/aw/device/ui_tree.py#L161)

返回下一层节点列表。递归查询后代用 `find_all`。

### `from_info` · 从属性字典构造元素

`UiElement.from_info(info: dict, resource_id: str='') -> UiElement | None`  [UiElement.from_info](../../../../src/exfw/aw/device/ui_tree.py#L104)

已有 UIAutomator 信息字典时用 `UiElement.from_info` 转换，已有 XML 可用 `UiTree(xml, size=(width, height))`。两种类型均从 `exfw.aw.device` 导入。
