# 显示模型用例

亮度、显示模式、环境光和显示参数测试使用 [DisplayCase](base_case.py)。上级 conftest.py 加载 exfw.pytest_framework.plugin。测试床按 main 或唯一设备选取。见 [模型配置与命令](README.md)。

| 需求 | 使用对象与现场信息 |
| --- | --- |
| 页面操作 | self.display.open_display_settings()、set_auto_brightness(enabled)、set_brightness_progress(progress)。前两个页面标题或开关文字不匹配时再核实 labels。多条滑轨需确认唯一 resource_id。 |
| 系统读写 | self.device 是 AdbDriver。get_brightness() 返回系统设置值。不要把它与滑轨比例、算法日志或实测亮度混用。 |
| 显示日志 | self.display_logs.recording() 内先 mark()，再触发动作，用 since=mark 等待新样本。独立选择 wait_brightness、wait_mode 或 wait_ambient_lux。等待稳定不能证明达到指定目标值。 |
| 显示配置 | self.display_config 和 self.device.environment 的副作用、适用设备及恢复语义查阅 README。环境模拟值读回不能代替算法日志验证。 |

需要现场时可用 list_actions(model="display") 查询复用入口。只为找控件时不要改变亮度。优先读取当前配置并按需求恢复。fixture 收尾会停止日志和关闭配置对象，不会自动恢复所有设备设置。不要套用动态模型的 Trace、桌面断言或运行期 AI 入口。

## 只验证设置项是否存在

只要求到达显示页时用 self.display.open_display_settings()。要求从设置列表点击进入时传 `via_ui=True`。若要检查入口本身，分步观察和断言。进入后核对实际页面，再查询下一层控件。仅在设置首页看到“显示和亮度”这一行，不能证明已进入显示页。

若误入其他分类，先 observe 核对落点，能安全返回时 back，重新定位入口。确认替代路径可用后再写入用例。

设置项随设备和版本变化，当前分类无结果时可用系统设置搜索核实名称和目录。搜索结果只能作为查找线索。明确要求从指定页面进入时，仍须确认该入口，不能把其他分类或名称相近的功能当成目标。

通过同一行的标题、父子关系、控件类型或 checkable 属性确认开关归属。只检查存在时不点开关，也不调用设置方法。点击整行也可能切换状态，只有能确认是导航入口时才进入。用户只要求存在时不要额外断言 checked 为真。

参考 [亮度滑轨与增量日志](examples/brightness.py)。在假设设备会持续输出亮度样本的前提下，示例检查调整后有稳定的新样本。
