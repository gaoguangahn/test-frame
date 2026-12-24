# 显示模型

编写用例时参阅[模型指南和示例](../../../../ai/coding/models/display/GUIDE.md)。

显示模型复用通用 pytest 的测试床、设备、步骤和结果记录。模型根目录只保留入口和基类，显示专属能力按职责分模块：

```text
display/
├── __init__.py              # 导出 DisplayCase
├── base_case.py             # 注入能力、管理用例结束时的清理
├── capture/logcat.py        # 复用 AW 采集器、增量读取和等待新样本
├── analyse/logs.py          # 显示亮度、算法环境光、显示模式解析
└── preset/display_config.py # 显示 XML 参数读取、修改、恢复
```

`self.device` 保持为 `AdbDriver`。模型额外提供 `self.display_logs`、`self.display_config`。显示模型不请求 AI 工厂，不初始化旧 AI 实现。

页面操作直接调用 `self.device`，系统亮度和自动亮度读写使用 `self.device.display`。同一组用例共用的准备和恢复步骤放在用例文件的 `case_setup` 中。

## 接入用例

在用例目录的 `conftest.py` 加载通用插件：

```python
pytest_plugins = ["exfw.pytest_framework.plugin"]
```

用例继承 `DisplayCase`，在项目中配置测试床并通过 `--testbed NAME` 选择。`main` 为主设备；仅配置一台设备时可以直接使用它。执行参数采用 YAML 顶层的 `execution`：配置 `name`、`output_dir`，需要重复执行时设置 `rounds`。每次运行使用尚未占用的任务名。

参见[亮度示例](../../../../ai/coding/models/display/examples/brightness.py)，用 `ExitStack` 在修改前登记恢复操作，结束时先恢复亮度档位，再恢复自动亮度模式。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/display --testbed NAME
```

[用例 API 与环境模拟示例](../../../../ai/api/models/display/INDEX.md)
