# 显示模型用例

亮度、显示模式、环境光和显示参数测试使用 [DisplayCase](base_case.py)。上级 conftest.py 加载 exfw.pytest_framework.plugin。测试床按 main 或唯一设备选取。见 [模型配置与命令](README.md)。

| 需求 | 使用对象与现场信息 |
| --- | --- |
| 页面操作 | self.display.open_display_settings()、set_auto_brightness(enabled)、set_brightness_progress(progress)。前两个页面标题或开关文字不匹配时再核实 labels。多条滑轨需确认唯一 resource_id。 |
| 系统读写 | self.device 是 AdbDriver。get_brightness() 返回系统设置值。不要把它与滑轨比例、算法日志或实测亮度混用。 |
| 显示日志 | self.display_logs.recording() 内先 mark()，再触发动作，用 since=mark 等待新样本。独立选择 wait_brightness、wait_mode 或 wait_ambient_lux。等待稳定不能证明达到指定目标值。 |
| 显示配置 | self.display_config 和 self.device.environment 的副作用、适用设备及恢复语义查阅 README。环境模拟值读回不能代替算法日志验证。 |

需要现场时可用 list_actions(model="display") 查询复用入口。只为找控件时不要改变亮度。优先读取当前配置并按需求恢复。fixture 收尾会停止日志和关闭配置对象，不会自动恢复所有设备设置。不要套用动态模型的 Trace、桌面断言或运行期 AI 入口。

参考 [亮度滑轨与增量日志](examples/brightness.py)。在假设设备会持续输出亮度样本的前提下，示例检查调整后有稳定的新样本。
