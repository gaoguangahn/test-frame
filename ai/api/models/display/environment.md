# 显示模型的环境模拟

通过 `self.device.environment` 设置模拟输入，通过 `self.display_logs` 检查算法输出。参数限制见 [AW 荣耀环境模拟](../../aw/device/system.md#荣耀环境模拟)。

## 环境光模拟与生效观察

以下示例要求设备已有可读写的 Lux 模拟文件，并且算法会按预期报告环境光。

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

设备测试环境需预先准备好温控工具、权限和恢复流程。先通过 `push_thermal_test()` 推送工具，再按目标设备的传感器编号与原始单位写入。不同设备的编号和单位不能直接复用。

```python
environment = self.device.environment
environment.set_mock_temperatures({29: 25000, 28: 25000, 22: 25000})
```

上述示例假设工具已部署且可执行。恢复温度注入、服务状态和工具文件由用例负责，结束设备连接不会自动恢复。
