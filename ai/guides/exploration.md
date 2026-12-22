# 用 exfw-device 补充现场信息

生成和调试用例共用本指南。设备操作以当前任务的授权范围为准。连接环境和项目 MCP 的启用方式见[首次使用](../../docs/ai/README.md)。

## 连接和操作

- 要查真机时直接调用 `exfw-device` 的 `list_devices`。多机按用户或测试床指定的序列号选择。已有本次有效连接时直接复用，无需重复查 ADB、读服务源码或检查 pytest 配置。
- 工具未列出时按服务名和方法名检索。子 Agent 缺工具时尽早交由已接入的主会话操作。仍不可用时按[首次使用](../../docs/ai/README.md)核对宿主接入，报告具体缺口，继续不依赖设备的工作。只有成功查询返回空列表才能判断当前没有可用设备。
- `connect_device` 返回首轮观察。连接可在同一任务中复用，结束、中断或交接 pytest 时调用 `disconnect_device`。
- 每种设备动作都有独立工具及参数定义。直接向目标工具传最新 `observation_id` 和该工具的参数。按 `after.observation_id` 串行续接，动作后的页面状态以 `after` 为准。
- 使用 `start_pkg` 按包名启动，包名未知时用 `find_apps` 核实。按桌面图标启动时用 `start_app`，图标文字或描述可先通过桌面上的 `find_elements` 确认。`stop_app` 接收明确的包名。
- 目标输入框已聚焦时无需再点击，直接用 `replace_focused_text` 替换聚焦框中的内容。动作回执的 `args` 省略原文，后续页面仍可能显示输入内容。

## 确认定位

观察摘要最多返回 40 个交互控件。用 `find_elements` 在本轮可见树里按 `keyword` 查文本、描述与资源 ID，传 `detail=true` 查看父子关系、类型、状态和可直接传给 `click` 的属性组合。结果多时用 `offset` 翻页。如何处理相似控件和动态文字，查[控件定位与稳定性](../knowledge/shared/locators.md)。

以下是调用 `click` 的参数示例。

```json
{"observation_id":"obs_2","text":"屏幕刷新率"}
```

- `click` 和 `long_click` 支持组合 `text`、`description`、`resourceId`，也可单独传当轮 `element_id` 或 `point_1000`（两轴均为 0 到 1000）。查询字段 `resource_id` 对应动作参数 `resourceId`。
- `slide` 的 `direction` 表示手指移动方向。也可以成对传千分坐标 `start_1000`、`end_1000`。`times` 指次数，`interval` 单位为秒。
- 定位不清时用 `get_screenshot` 查看同轮截图。默认预览不清晰时传 `full_size=true`。快照只包含屏幕可见内容，换页或滚动后使用新一轮观察。
- 验证控件时记录归属和状态属性，供脚本写运行时断言。

## 刷新观察或转回编码

调用参数或定位校验失败时动作未发出，可继续检查该轮观察。观察编号过期、结果不确定或回执返回 `observation_error` 时，用 `observe` 读取最新状态。按[页面导航](../knowledge/exploration/common/navigation.md)判断能否继续。

回执中的 `action` 和 `args` 记录探索时实际调用的动作与参数。写脚本时根据动作发生的页面、业务目的和目标模型规范选择方法。坐标与其他回执数据的转换见[框架回执写法](../knowledge/coding/framework/GUIDE.md#将探索回执写入脚本)。
