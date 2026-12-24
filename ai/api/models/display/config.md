# 显示模型的 XML 配置

`self.display_config` 绑定主设备。前提是当前设备允许读写目标文件。接口不自动提权、重新挂载、重启或触发算法重载。

## XML 配置处理

### `find_lcd_config` · 找到设备端配置文件

`self.display_config.find_lcd_config(*, directory: str='/product_h/etc/xml/lcd', prefix: str='LABCConfig_160') -> str`  [DisplayConfig.find_lcd_config](../../../../src/exfw/models/display/preset/display_config.py#L58)

按 `directory` 和文件名前缀 `prefix` 查找唯一的 LCD 配置，返回设备路径。候选不唯一时需明确提供目标文件路径。

### `get_parameter` · 读取

`self.display_config.get_parameter(remote_path: str, name: str) -> str`  [DisplayConfig.get_parameter](../../../../src/exfw/models/display/preset/display_config.py#L55)

XML 参数 按名称读取指定文件中的参数文本，缺失或重复时抛出异常。可读取 `<ManualMode>...</ManualMode>` 或 `<param name="IntervalTime">...</param>`。

## 修改与恢复

### `update_parameters` · 修改配置参数

`self.display_config.update_parameters(remote_path: str, values: Mapping[str, str | int | float]) -> None`  [DisplayConfig.update_parameters](../../../../src/exfw/models/display/preset/display_config.py#L70)

`values` 为已有参数名到字符串或数值的字典。首次修改前保存完整原文件。适合跨步骤生效的配置修改。

### `temporary_parameters` · 在代码块内临时修改配置

`self.display_config.temporary_parameters(remote_path: str, values: Mapping[str, str | int | float])`  [DisplayConfig.temporary_parameters](../../../../src/exfw/models/display/preset/display_config.py#L120)

进入 `with` 后写入参数，退出时恢复原文件，包括异常退出。同一路径已有未恢复修改时不能再次开启临时修改。

```python
config = self.display_config
path = config.find_lcd_config()
before = config.get_parameter(path, "ManualMode")
with config.temporary_parameters(path, {"ManualMode": 0}):
    assert config.get_parameter(path, "ManualMode") == "0"
assert config.get_parameter(path, "ManualMode") == before
```

此例仅检查配置文件内容。需要确认算法生效时按设备要求加载配置并核对[显示日志](logs.md)。

### `restore` · 还原原始配置

`self.display_config.restore(remote_path: str | None=None) -> None`  [DisplayConfig.restore](../../../../src/exfw/models/display/preset/display_config.py#L103)

传 `remote_path` 还原单个文件，省略时还原全部已备份文件。

### `close` · 关闭配置管理器

`self.display_config.close() -> None`  [DisplayConfig.close](../../../../src/exfw/models/display/preset/display_config.py#L129)

恢复管理器持有的全部修改。显示模型在用例结束时自动调用。
