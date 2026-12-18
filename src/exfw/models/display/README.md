# 显示模型

编写用例时参阅[模型指南和示例](CASE_GUIDE.md)。

显示模型复用通用 pytest 的测试床、设备、步骤和结果记录。模型根目录只保留入口和基类，显示专属能力按职责分模块：

```text
display/
├── __init__.py              # 导出 DisplayCase
├── base_case.py             # 注入能力、管理用例结束时的清理
├── device/scenarios.py      # 显示设置页面和控件操作
├── capture/logcat.py        # 复用 AW 采集器、增量读取和等待新样本
├── analyse/logs.py          # 显示亮度、算法环境光、显示模式解析
└── preset/display_config.py # 显示 XML 参数读取、修改、恢复
```

`self.device` 保持为 `AdbDriver`。模型额外提供 `self.display`、`self.display_logs`、`self.display_config`。显示模型不请求 AI 工厂，不初始化旧 AI 实现。

## 进入显示设置

默认调用 `self.display.open_display_settings()`，先通过 android.settings.DISPLAY_SETTINGS 直达。系统不支持或无法确认落点时，改从设置列表查找。要测试列表入口时传 `via_ui=True` 跳过直达。labels 指定备选标题，max_swipes 限制上滑次数。

列表中只点击位置稳定且唯一的入口。跳转后结合前台设置包、Activity 和页面内容确认到达，通用 Activity 需要同时看到标题和亮度相关控件。无法确认时抛出 OperationError，调用方先检查实际页面，再决定如何恢复。设备断连直接上报。

## 接入用例

在用例目录的 `conftest.py` 加载通用插件：

```python
pytest_plugins = ["exfw.pytest_framework.plugin"]
```

用例继承 `DisplayCase`，在项目中配置测试床并通过 `--testbed NAME` 选择。`main` 为主设备；仅配置一台设备时可以直接使用它。执行参数采用 YAML 顶层的 `execution`：配置 `name`、`output_dir`，需要重复执行时设置 `rounds`。每次运行使用尚未占用的任务名。

```python
from exfw.models.display import DisplayCase


class TestDisplay(DisplayCase):
    def test_brightness_control(self):
        self.step("进入显示设置并关闭自动亮度")
        self.display.open_display_settings()
        self.display.set_auto_brightness(False)
        self.display.set_brightness_progress(0.5)
        assert self.device.get_auto_brightness() is False
```

```powershell
.\.venv\Scripts\python.exe -m pytest tests/display --testbed NAME
```

`set_brightness_progress()` 的比例为 0～1，使用设备坐标点击 SeekBar。页面存在多个滑动条时，必须指定 `resource_id`。`inset` 为两端滑轨内缩的像素数，默认 10，可根据控件调整。UI 开关通过文本所在行寻找，或直接传 `resource_id`；只在状态需要改变时点击，并读回 `checked` 确认。

## 环境光模拟与生效观察

设备层的 `device.environment` 提供荣耀环境的单步操作，路径配置在 `HonorProfile` 中：

- `get_mock_ambient_lux()`：读取 Lux 文件的模拟输入值，单位 lx。
- `set_mock_ambient_lux(lux)`：向 Lux 文件写入照度，文件不存在时可以直接创建。
- `push_thermal_test(local_path=None)`：推送温控工具。
- `set_mock_temperatures(values)`：执行温控工具设置原始整数值。

这些方法不记录原状态，不自动备份、读回、准备环境或恢复。需要恢复原值时，用例显式保存和恢复，例如在 Lux 文件已经存在的测试环境中：

```python
environment = self.device.environment
original = environment.get_mock_ambient_lux()
with self.display_logs.recording():
    mark = self.display_logs.mark()
    try:
        environment.set_mock_ambient_lux(500)
        assert environment.get_mock_ambient_lux() == 500
        sample = self.display_logs.wait_ambient_lux(500, tolerance=5, timeout=20, since=mark)
        assert sample.value >= 495
    finally:
        environment.set_mock_ambient_lux(original)
```

文件读回仅确认模拟输入；`wait_ambient_lux()` 观察显示算法日志中的 `mAmbientLux`。算法可能经过滤波，该日志是否存在及其目标值需要结合设备确认。恢复之前的输入值不等于退出模拟；退出真实传感器模拟的步骤由用例按目标设备的机制执行。

## 温控模拟

`push_thermal_test()` 默认推送旧显示用例提供的 ARM64 工具，目标为 `HonorProfile.thermal_tool_path`，默认 `/system/bin/thermalTest`。也可以传入自己的本地工具路径。这个方法只推送，不修改权限或保存原工具。

`set_mock_temperatures()` 接受传感器编号到工具原始整数值的映射，不转换编号和温度单位，不启动或停止系统服务。以下是旧用例中的准备步骤，是否需要执行以及执行顺序由用例负责：

```python
self.device.adb_cmd("remount")
self.device.shell_cmd("dumpsys DubaiService --setTrState 0")
self.device.shell_cmd("stop thermal-daemon")
self.device.environment.push_thermal_test()
self.device.shell_cmd("chmod 755 /system/bin/thermalTest")
self.device.environment.set_mock_temperatures({29: 25000, 28: 25000, 22: 25000})
# 后续修改模拟温度，直接再次调用。
self.device.environment.set_mock_temperatures({29: 37000, 28: 37000, 22: 37000})
```

恢复工具、退出温度注入和恢复服务状态由测试流程显式处理，设备关闭不会自动执行这些命令。相同准备流程被多个用例重复使用时，再放进显示模型的 `preset/` 模块。

## 日志采集和等待

`DisplayLogs` 继承 AW `ContinuousCollector`，用 `CmdRunner` 执行限定 SN 的 logcat 命令，日志保存到当前用例的 `display/display_logcat.log`。没有单独的采集线程或显示模型 pytest 插件。

```python
with self.display_logs.recording():
    mark = self.display_logs.mark()
    self.display.set_brightness_progress(1)
    sample = self.display_logs.wait_brightness(
        expected=800, tolerance=15, stable_for=2, timeout=20, since=mark,
    )
    self.step("亮度达到目标", brightness=sample.value)
```

`wait_brightness()` 提取 `setDisplayBrightness. {第一个字段, 第二个字段, ...}` 的第二个字段，保留原始单位，不将其命名为 nit，也不与系统 `screen_brightness` 档位混用。稳定表示收到至少一个新样本后，窗口内数值变化不超过 `stability_tolerance`，默认 1；标记后没有任何新亮度样本时等待总超时，不使用标记前的旧值。停止采集后仍可以 `read_samples()` 读取已有日志。

未指定 `since` 的等待会在调用时标记当前末尾，因此需要观察刚刚触发的操作时，应在操作之前显式 `mark()`。等待只解析完整行。`wait_mode("MODE_IMAGE", since=mark)` 识别显示引擎 `DE H =DE` 的 `MODE_*` 日志。

## XML 配置处理

```python
path = self.display_config.find_lcd_config()
maximum = int(self.display_config.get_parameter(path, "ManualBrightnessMaxLimit"))
with self.display_config.temporary_parameters(path, {"ManualMode": 0}):
    # 执行需要该配置的显示测试。
    self.step("读取配置限值", maximum=maximum)
```

支持 `<ManualMode>...</ManualMode>` 和 `<param name="IntervalTime">...</param>` 两种参数形式。参数不存在、重复或 LCD 配置候选不唯一时明确报错。修改时保留其他参数和 XML 注释，恢复使用首次修改前的完整文件。`update_parameters()` 的改动也会在用例结束时自动恢复；独立使用辅助对象时应调用 `close()`。

配置处理不主动 root/remount/reboot，也不假定 push 后配置立刻生效。需要重启或重新加载配置的流程由具体用例明确执行。

用例结束时尝试恢复模型管理的 XML 配置和停止日志。环境模拟、系统服务、页面操作和亮度设置的恢复由测试流程显式处理。
