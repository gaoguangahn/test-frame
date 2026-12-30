# 显示模型

编写用例时参阅[模型指南和示例](GUIDE.md)。

显示模型复用通用 pytest 的测试床、设备、步骤和结果记录。

```text
display/
├── __init__.py              # 导出 DisplayCase
├── base_case.py             # 注入能力、管理用例结束时的清理
├── analyse/logs.py          # 显示亮度、算法环境光、显示模式解析
└── preset/display_config.py # 显示 XML 参数读取、修改、恢复
```

`self.device` 为 `AdbDriver`。模型提供 `self.display_config` 管理显示配置，已有设备日志可用 [parse_display_line](analyse/logs.py) 离线解析。

页面操作直接调用 `self.device`，系统亮度和自动亮度读写使用 `self.device.display`。单文件共用的准备和恢复步骤放在类内或文件内的 `case_setup` 中，跨文件复用时放到最近的公共目录 `conftest.py`。见[目录级 fixture 示例](../../pytest_framework/README.md#如何组织-fixture)。

## 接入用例

在测试套顶层 `tests/conftest.py` 加载通用插件，已注册的项目可以直接使用。

```python
pytest_plugins = ["exfw.pytest_framework.plugin"]
```

用例继承 `DisplayCase`。单床自动选择，多床用 `--testbed NAME` 指定。默认使用 `main` 或床内唯一设备。可在 YAML 顶层的 `execution` 配置 `name` 和 `output_dir`，省略名称会分配独立目录。整套多轮使用 `--exfw-rounds N`，单例重复使用 `@pytest.mark.exfw_repeat(N)`。

参见[亮度示例](examples/brightness.py)，用 `ExitStack` 在修改前登记恢复操作，结束时先恢复亮度档位，再恢复自动亮度模式。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/display --testbed NAME
```

用 `search_api` / `get_api` 查询显示模型方法。模拟输入操作见[环境模拟示例](environment.md)。
