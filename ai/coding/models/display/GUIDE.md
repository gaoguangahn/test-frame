# 显示模型用例

亮度、显示模式、环境光和显示参数测试使用 [DisplayCase](../../../../src/exfw/models/display/base_case.py)。上级 conftest.py 加载 exfw.pytest_framework.plugin。测试床按 main 或唯一设备选取。

## 探索前需要确认的信息

按用例选择核实的内容，例如设置项名称与所属页面、开关与标题的对应关系、滑轨可操作区域、用于断言的状态特征。涉及系统设置时，从[系统设置索引](../../../knowledge/apps/com.android.settings/INDEX.md)选当前场景。

## 编写用例

- 页面操作和系统亮度按 [AW 设备手册](../../../api/aw/device/INDEX.md) 查方法。验证滑轨交互时操作真实控件。系统档位、滑轨比例、算法日志和实测亮度分别判断。
- 日志、配置文件和环境模拟按需读 [显示模型方法](../../../api/models/display/INDEX.md) 的对应章节。验证算法生效时以目标日志或实测为准。

只为找控件时保持亮度原值。优先读取当前配置并按需求恢复。fixture 收尾会停止日志和关闭配置对象，不会自动恢复所有设备设置。不要套用动态模型的 Trace、桌面断言或运行期 AI 入口。

## 组织用例

有 Feature 编号时，按 Feature_Number 组织文件和测试类，文件开头写 Feature_Name。每个 TestCase_Number 对应一个测试方法，文档字符串写 TestCase_Name。

同一组用例通过 `case_setup` 和 `indirect=True` 传入各自的准备参数。修改前读取原值，用 `ExitStack` 登记恢复，先恢复亮度档位再恢复自动亮度。检查默认状态时保留原始现场。仅本组复用的逻辑留作文件内的私有方法。


## 读取设置选项的写法

脚本只需进入显示页且设备支持时，可用 `self.device.start_intent("android.settings.DISPLAY_SETTINGS")`。任务要求验证列表入口或指定操作路径时，在脚本中保留该路径，并断言已到达预期页面。

只核对指定选项时按已确认的名称定位。任务要求枚举时再读取列表，并区分标题、说明和当前值。多组同名控件按[结构化控件查询](../../../api/aw/device/ui.md#结构化控件查询)限定所在容器。

示例适用于已确认页面标题是 `android:id/action_bar_title`、目标列表每一行的名称是 `android:id/title` 且同页无其他分组的情况。其他页面按实际容器限定范围。

```python
# 用独立的页面标志确认落点，预期选项缺失时仍然要记录实际列表。
assert self.device.find_element(
    resourceId="android:id/action_bar_title", text=page_title, timeout=5
) is not None, f"未进入{page_title}"
titles = self.device.find_elements(resourceId="android:id/title")
options = [title.text.strip() for title in titles if title.text.strip()]
self.test_logger.info("%s 可用选项 %s", page_title, options)
assert options, f"{page_title}未提取到选项"
assert expected in options, f"缺少{expected}，实际选项 {options}"
```

`page_title` 取已核实的页面标题，`expected` 取用例要求。列表跨屏时合并各屏结果。

## 交付自查

- 只读场景不点选项或开关。要求枚举时检查是否会因按预期值过滤而漏项。
- 写入设置时核对档位、滑轨比例和日志单位。要求恢复时确认异常路径也会恢复本次原值。
