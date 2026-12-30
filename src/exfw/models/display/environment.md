# 显示模型的环境模拟

通过 `self.device.environment` 设置模拟输入。用 `search_api` 搜索环境模拟方法，再用 `get_api` 查询 `HonorEnvironmentCapability` 的参数限制。

## 环境光模拟

以下示例要求设备已有可读写的 Lux 模拟文件。

```python
environment = self.device.environment
original = environment.get_mock_ambient_lux()
try:
    environment.set_mock_ambient_lux(500)
    assert environment.get_mock_ambient_lux() == 500
finally:
    environment.set_mock_ambient_lux(original)
```

文件读回仅确认模拟输入。验证显示算法时，可另外检查本次操作对应的 `mAmbientLux` 日志或实测结果。恢复输入值后，如需退出模拟，按目标设备的机制操作。

## 温控模拟

设备测试环境需预先准备好温控工具、权限和恢复流程。先通过 `push_thermal_test()` 推送工具，再按目标设备的传感器编号与原始单位写入。不同设备的编号和单位不能直接复用。

```python
environment = self.device.environment
environment.set_mock_temperatures({29: 25000, 28: 25000, 22: 25000})
```

上述示例假设工具已部署且可执行。恢复温度注入、服务状态和工具文件由用例负责，结束设备连接不会自动恢复。
