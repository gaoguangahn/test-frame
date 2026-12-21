# 显示模型用例

亮度、显示模式、环境光和显示参数测试使用 [DisplayCase](base_case.py)。上级 conftest.py 加载 exfw.pytest_framework.plugin。测试床按 main 或唯一设备选取。见 [模型配置与命令](README.md)。

| 需求 | 使用对象与现场信息 |
| --- | --- |
| 页面操作 | 用 `self.device` 打开应用、查控件、点击和滑动。验证滑轨交互时操作真实控件。 |
| 系统读写 | 用 `self.device.display` 的 `get_brightness()`、`set_brightness()`、`get_auto_brightness()`、`set_auto_brightness()`。系统档位与滑轨比例、算法日志、实测亮度分别判断。 |
| 显示日志 | self.display_logs.recording() 内先 mark()，再触发动作，用 since=mark 等待新样本。独立选择 wait_brightness、wait_mode 或 wait_ambient_lux。等待稳定不能证明达到指定目标值。 |
| 显示配置 | self.display_config 和 self.device.environment 的副作用、适用设备及恢复语义查阅 README。环境模拟值读回不能代替算法日志验证。 |

需要现场时可用 list_actions(model="display") 查询公共设备动作。只为找控件时不要改变亮度。优先读取当前配置并按需求恢复。fixture 收尾会停止日志和关闭配置对象，不会自动恢复所有设备设置。不要套用动态模型的 Trace、桌面断言或运行期 AI 入口。

## 组织用例

有 Feature 编号时，按 Feature_Number 组织文件和测试类，文件开头写 Feature_Name。每个 TestCase_Number 对应一个测试方法，文档字符串写 TestCase_Name。

同一组用例通过 `case_setup` 和 `indirect=True` 传入各自的准备参数。修改前读取原值，用 `ExitStack` 登记恢复，先恢复亮度档位再恢复自动亮度。检查默认状态时保留原始现场。仅本组复用的逻辑留作文件内的私有方法。

## 确认页面与设置项

脚本只需进入显示页且设备支持时，可用 `self.device.start_intent("android.settings.DISPLAY_SETTINGS")`。要求从设置列表进入时，打开设置并点击已确认的入口。若要检查入口本身，分步观察和断言。进入后核对实际页面，再查询下一层控件。仅在设置首页看到“显示和亮度”这一行，不能证明已进入显示页。

若误入其他分类，先 observe 核对落点，能安全返回时用 call_action 调用 device.back，重新定位入口。确认替代路径可用后再写入用例。

设置项随设备和版本变化，当前分类无结果时可用系统设置搜索核实名称和目录。搜索结果只能作为查找线索。明确要求从指定页面进入时，仍须确认该入口，不能把其他分类或名称相近的功能当成目标。

通过同一行的标题、父子关系、控件类型或 checkable 属性确认开关归属。只检查存在时不点开关，也不调用设置方法。点击整行也可能切换状态，只有能确认是导航入口时才进入。用户只要求存在时不要额外断言 checked 为真。

只验证指定选项时直接按已核实的名称定位。用户要求枚举所有选项时才需要读取列表，区分标题和说明，不要切换选项来探查。

参考 [系统亮度与增量日志](examples/brightness.py)。在假设设备会持续输出亮度样本的前提下，示例检查调整后有稳定的新样本。

## 读取设置选项的写法

先用 `find_elements(detail=true)` 确认页面标题与选项行的属性。仅凭截图上的几个值无法确定如何枚举选项。下面示例适用于已确认页面标题是 `android:id/action_bar_title`、目标列表每一行的名称是 `android:id/title` 且同页无其他分组的情况。其他页面按实际容器限定范围。

```python
from xml.etree import ElementTree as ET

# 用独立的页面标志确认落点，预期选项缺失时仍然要记录实际列表。
assert self.device.find_element(
    resourceId="android:id/action_bar_title", text=page_title, timeout=5
) is not None, f"未进入{page_title}"
root = ET.fromstring(self.device.dump_ui_hierarchy(compressed=False))
titles = root.findall(".//node[@resource-id='android:id/title']")
options = [text for node in titles if (text := node.get("text", "").strip())]
self.test_logger.info("%s 可用选项 %s", page_title, options)
assert options, f"{page_title}未提取到选项"
assert expected in options, f"缺少{expected}，实际选项 {options}"
```

`page_title` 取已核实的页面标题，`expected` 取用例要求。列表跨屏时合并各屏结果。

## 交付自查

- 只读场景不点选项或开关。要求枚举时检查是否会因按预期值过滤而漏项。
- 写入设置时核对档位、滑轨比例和日志单位。要求恢复时确认异常路径也会恢复本次原值。
