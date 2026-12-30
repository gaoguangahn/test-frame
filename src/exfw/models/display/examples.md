# 显示设置与配置示例

## 读取设置选项的写法

脚本只需进入显示页且设备支持时，可用 `self.device.start_intent("android.settings.DISPLAY_SETTINGS")`。任务要求验证列表入口或指定操作路径时，在脚本中保留该路径，并断言已到达预期页面。

只核对指定选项时按已确认的名称定位。任务要求枚举时再读取列表，并区分标题、说明和当前值。多组同名控件限定所在容器，结构化查询参数通过 `get_api` 查询 `AdbDriver.find_elements`。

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

## 临时修改配置

`self.display_config` 绑定主设备，用例结束时自动关闭。环境输入与温控模拟见[环境模拟示例](environment.md)。

配置修改要求目标文件读写权限。首次修改前会备份完整原文件，临时修改块异常退出时也会恢复。同一路径已有未恢复修改时不能再次临时修改。

```python
config = self.display_config
path = config.find_lcd_config()
before = config.get_parameter(path, "ManualMode")
with config.temporary_parameters(path, {"ManualMode": 0}):
    assert config.get_parameter(path, "ManualMode") == "0"
assert config.get_parameter(path, "ManualMode") == before
```

读回只检查文件内容，确认算法生效仍需按设备要求加载配置并核对目标日志或实测。配置管理器不会代替用例恢复所有设备设置。
