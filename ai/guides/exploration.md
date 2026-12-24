# 用 exfw-device 补充现场信息

生成和调试用例共用本指南。设备操作以当前任务的授权范围为准。连接环境和项目 MCP 的启用方式见[首次使用](../../docs/ai/README.md)。

## 探索边界

- 生成和 Debug 补查现场时，连接设备、读取实时状态、获取截图和执行动作只走 `exfw-device` MCP。不得用临时 Python 调 AW、ADB、投屏控制或其他工具绕行。工具不足时用已有资料继续，说明仍缺的证据。
- Agent 可直接看图、放大或裁剪已有截图、分析控件与日志、查源码，也可用 Python 离线计算坐标。默认不另装或运行 OCR、CV 程序来分析探索截图。信息足够就继续下一步。
- 正式脚本可按模型规范调用未暴露为 MCP 的 AW 方法。获授权的 pytest 回放按[执行指南](execution.md)进行。

## 探索路径与停止条件

先明确这次观察会决定脚本的哪一处写法。判断是否需要执行一个动作时，要考虑它对后续状态的影响，即使它的调用方式已经确定。

- **到达目标**。优先沿用户描述的路径连续探索，保留顺路且成本低的前置操作。不要用直达页面或写系统设置替代指定路径。重复或长时任务按[负载缩减原则](execution.md#测试负载缩减)取舍。路径受阻时按[现场条件不足时的处理](../skills/generate-case/SKILL.md#现场条件不足时)补查独立步骤。
- **判断能否继续**。先用动作回执的 `after` 判断下一步所需的页面、目标或状态是否就绪。信息不足再查控件、看图或刷新。遇到[遮挡或异常跳转](../knowledge/exploration/common/navigation.md#处理阻碍)时先确认实际落点，别在错误页面继续操作。
- **信息足够就停**。操作写法、必要的页面条件和已知干扰处理都有依据后，转向下一个缺口或编码。无需逐步追加观察、反复启动碰运气或为证明脚本能跑而手动走完余下流程。

例如用例要求启动应用、首页上滑和下滑各三次、再搜索。为了查搜索入口，启动后先看广告是否挡住首页，顺路执行这几次滑动，确认搜索框是否随滚动隐藏或恢复。若改成往返一百轮且仅为增加负载，探索时可缩减，脚本仍写一百轮。

## 连接和操作

- 要查真机时直接调用 `exfw-device` 的 `list_devices`。多台在线时按用户或测试床指定的序列号连接。已有本次有效连接时直接复用，无需重复查 ADB、读服务源码或检查 pytest 配置。
- 工具未列出时按服务名和方法名检索。子 Agent 缺工具时尽早交由已接入的主会话操作。仍不可用时按[首次使用](../../docs/ai/README.md)核对宿主接入，报告具体缺口，继续不依赖设备的工作。只有成功查询返回空列表才能判断当前没有可用设备。
- `connect_device` 返回首轮观察。连接可在同一任务中复用，结束、中断或交接 pytest 时调用 `disconnect_device`。
- 每种设备动作都有独立工具及参数定义。直接向目标工具传最新 `observation_id` 和该工具的参数。按 `after.observation_id` 串行续接，动作后的页面状态以 `after` 为准。
- 使用 `start_pkg` 按包名启动，包名未知时用 `find_apps` 核实。按桌面图标启动时用 `start_app`，图标文字或描述可先通过桌面上的 `find_elements` 确认。`stop_app` 接收明确的包名。
- 已知入口时可用 `start_activity` 或 `start_intent`，例如通过 `action="android.settings.DISPLAY_SETTINGS"` 打开显示设置。`open_control` 打开控制中心，`open_notification` 打开通知栏，`press` 发送系统按键。
- 目标输入框已聚焦时无需再点击，直接用 `replace_focused_text` 替换聚焦框中的内容。动作回执的 `args` 省略原文，后续页面仍可能显示输入内容。

## 多设备协作

- 先把业务角色对应到测试床的设备名和 `serial`，确认双方账号、联系人和授权范围。角色不明确时先澄清，不按 ADB 列表顺序猜测。
- 分别调用 `connect_device(serial=...)`，无需断开上一台。重复连接会复用连接并刷新该机。为每个角色保留各自的最新 `observation_id`，动作、控件查询和截图都用目标设备的编号。按回执中的 `serial` 更新对应角色，`element_id` 只在所属快照内有效。
- 多台已连接时，`observe`、`find_apps` 和下方五个系统查询都要指定 `serial`。息屏无快照时用 `unlock(serial=...)`。仅连接一台时可省略。
- 设备之间的通知、通话等事件不会自动刷新对端快照。主叫发出呼叫后，在被叫端 `observe(serial=...)` 确认来电再接听，随后刷新主叫端确认接通。截图和控件查询只读缓存。探索与脚本都应在接收端限时等待触发结果，避免重复发起。脚本按测试床角色访问设备，分别清理。
- 结束或交接 pytest 前，对本次连接的设备逐台 `disconnect_device(serial=...)`。确定所有连接都可释放时用 `disconnect_device(all_devices=true)`。

## 读取和调整系统状态

- `screen_state`、`get_orientation`、`get_auto_rotation`、`get_brightness`、`get_auto_brightness` 直接读取当前值，无需传观察编号，也不刷新页面快照。页面自行变化时用 `observe`。
- 按需调整设置前先读原值，记录需恢复的状态。`set_orientation` 会锁定方向，注意 `set_auto_rotation` 的联动。`set_brightness` 使用设备支持的整数值，不能直接把 50% 写成 50。自动亮度由 `set_auto_brightness` 单独控制。
- `lock` 灭屏，`unlock` 唤醒并尝试解除非安全锁屏。仅当没有可用快照且 `screen_state` 为 `SLEEP` 时，可省略编号调用 `unlock`。亮屏不代表已解锁。

## 确认定位

观察摘要最多返回 40 个交互控件。用 `find_elements` 在本轮可见树里按 `keyword` 查文本、描述与资源 ID，传 `detail=true` 查看父子关系、类型、状态和可直接传给 `click` 的属性组合。结果多时用 `offset` 翻页。

以下是调用 `click` 的参数示例。

```json
{"observation_id":"obs_2","text":"屏幕刷新率"}
```

- `click`、`double_click` 和 `long_click` 支持组合 `text`、`description`、`resourceId`，也可单独传当轮 `element_id` 或 `point_1000`（两轴均为 0 到 1000）。查询字段 `resource_id` 对应动作参数 `resourceId`。
- `slide` 的 `direction` 表示手指移动方向。也可以成对传千分坐标 `start_1000`、`end_1000`。`times` 指次数，`interval` 单位为秒。
- 拖动滑块用 `drag`，指定 `start_1000`、`end_1000` 和秒数 `duration`。`pinch_in` 缩小，`pinch_out` 放大，中心用千分坐标，半径按屏宽千分值传入。
- 复杂手势按需使用。`touch_path` 的 `segments_1000` 如 `[[[200,500],[500,500],0.3],[[500,500],[500,800],0.2]]`，每段首尾相接。`multi_touch` 的 `paths_1000` 如 `[[[400,500],[200,500]],[[600,500],[800,500]]]`，两指各给一对起终点。
- 无可用控件或匹配不清时，按[控件与坐标选择原则](../knowledge/shared/locators.md)用 `get_screenshot` 查看同轮画面。预览不清时再传 `full_size=true`。目标清晰即可用 MCP 的 `point_1000` 点击，确认落点后按[回执示例](../knowledge/coding/framework/GUIDE.md#将探索回执写入脚本)改写为 Python 的 `point`。换页或滚动后使用新观察。
- 验证控件时记录归属和状态属性，供脚本写运行时断言。

## 刷新观察或转回编码

调用参数或定位校验失败时动作未发出，可继续检查该轮观察。观察编号过期、结果不确定或回执返回 `observation_error` 时，用 `observe` 读取最新状态。按[页面导航](../knowledge/exploration/common/navigation.md)判断能否继续。

回执中的 `action` 和 `args` 记录探索时实际调用的动作与参数。写脚本时根据动作发生的页面、业务目的和目标模型规范选择方法。坐标与其他回执数据的转换见[框架回执写法](../knowledge/coding/framework/GUIDE.md#将探索回执写入脚本)。
