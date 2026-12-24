# Python 用例 API

按测试模型确定入口，再查当前动作。下表只列差异，方法参数见各专题。MCP 用于探索，不能据工具列表推断脚本能力或照抄工具参数。涉及坐标先核对[回执转换](../coding/framework/GUIDE.md#将探索回执写入脚本)。

| 基类 | 主机与公共方法 | 模型扩展 |
| --- | --- | --- |
| [GenericCase](../coding/models/generic/GUIDE.md) | [原生 AW](aw/INDEX.md) | 直接使用公共入口 |
| [DisplayCase](models/display/INDEX.md) | 原生 AW，亮度与传感器模拟也走 AW | 显示日志与 XML 配置 |
| [DynamicCase](models/dynamic/INDEX.md) | 主机优先用模型包装和场景手势，其余转发 AW | 统计、采集、页面等待和遮挡处理 |

- 直接查[设备动作](aw/device/INDEX.md)或[其他 AW 能力](aw/INDEX.md)。专题列出对象、Python 签名、适用条件与示例。`*` 之后的参数按名称传入。属性不加括号。返回类型缺省时按说明使用，不凭调用成功推断业务断言成立。
- [公共上下文](../../src/exfw/pytest_framework/base_case.py)提供 `self.run_config`、`self.testbed_name`、`self.output_dir`、`self.current_round`、`self.case_artifacts`、`self.test_logger`。通用和显示模型共用下列 DeviceCase 入口。

## 公共设备入口

### `device` · 取得用例主设备

`self.device -> AdbDriver`  [DeviceCase.device](../../src/exfw/pytest_framework/device_case.py#L17)

优先取 main，否则取唯一设备。多机用 `self.devices["角色名"]`。动态模型单独处理主辅机和步骤。

### `step` · 记录业务步骤

`self.step(description: str, **extra: Any) -> dict[str, Any]`  [Step](../../src/exfw/pytest_framework/step.py#L63)

按业务意图记录说明和附加字段，返回步骤字典。例如 `self.step("进入搜索页", keyword="Magic9")`。

## 维护范围

收录用例能直接使用的公共入口。驱动已转发的底层实现仅记一次。新增模型或独立能力类时更新本索引及 `check.py` 的公开类范围。每个公开方法或属性单独写明用途、签名与结果，共享参数放在功能组开头。方法变更后运行 `python ai/api/check.py`，同步对应专题的参数、行为与示例。实现链接用于排查差异，无需通读源码。
