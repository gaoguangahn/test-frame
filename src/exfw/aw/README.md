# AW 设备能力与扩展约定

脚本优先使用模型已经提供的对象。按当前模型和设备角色用 MCP 的 `search_api`、`get_api` 查具体方法。这里说明模块边界，参数和默认值由源码维护。

## 脚本入口

表中的 `page_waiter` 和 `popup_handler` 表示当前设备的实例。动态模型主机直接用 `self.page_waiter` 和 `self.popup_handler`。其他模型按需创建，见[页面等待与遮挡](#页面等待与遮挡)。

| 目的 | 入口 | 判断范围 |
| --- | --- | --- |
| 读取当前前台，决定是否返回 | `self.device.top_activity()` | 单次读取，允许未知状态 |
| 等页面切换 | `page_waiter.wait_activity(...)` | 精确匹配类名，可再限制包名 |
| 同一 Activity 内等待内容变化 | `page_waiter.wait_ui(...)` | 检查业务要求的页面元素 |
| 等已知图像出现 | `page_waiter.wait_template(...)` | 本地模板匹配 |
| 尝试关闭一次遮挡 | `popup_handler.handle(...)` | 执行动作成功不代表下一页就绪 |
| 在指定时段内反复处理遮挡 | `popup_handler.handle_continuously(...)` | 覆盖整个窗口，返回处理次数 |

## 页面等待与遮挡

`wait_ui` 在每轮逐项检查页面特征，允许不同控件满足条件。验证同一控件的多项属性时，用 `find_element` 联合定位。严格要求同帧时检查同一份控件树。

桌面 Activity 随设备和启动器变化。需要确认返回桌面时，先在目标设备桌面上用 `top_activity()` 确认期望值，再用 `page_waiter.wait_activity(expected_activity)` 等待。不能用返回动作之后才读到的当前值作为预期。

[DynamicCase](../models/dynamic/base_case.py) 为每条用例按需创建主机等待器，`self.popup_handler` 直接复用 `self.page_waiter.popup_handler`。两者都使用包装后的 `main`，弹窗点击成功计一次，返回和失败的点击不计数。

通用、显示模型及动态辅助机按目标设备构造。单机传 `self.device`，多机可在同一条用例中分别创建实例。

```python
from exfw.aw.verify import PageWaiter

page_waiter = PageWaiter(self.device)
popup_handler = page_waiter.popup_handler
receiver_waiter = PageWaiter(self.devices["receiver"])
assert receiver_waiter.wait_activity(target, timeout=8), "接收端未进入目标页面"
```

只需处理弹窗时可从 `exfw.aw.popup` 导入 `PopupHandler`，直接使用 `PopupHandler(device)`。同一组用例共用的实例可以放进业务 fixture。AW 借用传入的设备，连接与释放由框架负责。

普通等待命中即返回。未命中时每次调用可选的 `on_failed`，每连续两次按传入的 watcher 规则尝试处理弹窗。回调和规则可能在同一轮执行，避免让两者重复操作同一遮挡。目标已经可见时不会处理覆盖层。只有显式开启 `cv=True` 时才以截图请求远程弹窗识别，请先确认截图可以发送。轮询超时不能中断已发出的设备或网络请求。

对已确认且允许关闭的干扰，可给 `handle` 或页面等待传 `watcher`。保留业务要验证的弹窗。目标已可见但仍被遮挡时单独调用 `handle`。

```python
watcher = [
    {"text": "跳过", "action": {"type": "click"}},
    {"text": "添加到主屏幕", "action": {"type": "click", "target": {"text": "取消"}}},
    {"description": "一键登录", "action": {"type": "back"}},
]
popup_handler.handle(watcher=watcher)
```

[识别条件](popup/rules.py)支持 `text`、`description` 及相应的 `_regex`，文字与描述任一命中即可。[点击目标](popup/watcher_detector.py)按 `resourceId`、`text`、`description` 顺序尝试，命中即停。只提供能独立识别目标的字段。

## 目录边界

| 目录 | 放什么 | 哪些由调用方决定 |
| --- | --- | --- |
| [device](device/README.md) | 单台设备连接、状态读取、手势、应用操作和设备配置 | 测试床角色、跨机流程、性能动作统计 |
| [verify](verify/page_waiter.py) | 等待条件、重试和超时 | 页面判据、是否断言、失败后是否恢复 |
| [popup](popup/handler.py) | [弹窗识别](popup/detector.py)与可选的点击、返回 | 允许关闭哪些遮挡、是否启用图像兜底 |
| [cv](cv/template_match.py) | 通用模板定位、OCR | 哪张图、哪段文字能证明业务结果 |
| [keyboard](keyboard/keyboard.py) | 输入工具与键盘操作 | 输入法的测试前置和清理 |
| [trace](trace/collector.py) | Perfetto 启停、设备状态管理、文件拉取和清理 | 采集区间、场景名、异常时是否保留当前文件、指标分析和上传 |
| [ai](ai/device_agent.py)、[observation.py](observation.py) | 运行期智能操作、与 MCP 共用的设备观察 | 用例设计、项目知识和跨会话记忆 |

模型通过 [AdbCommands](device/android/adb.py) 按指定 SN 执行命令、启动进程和传输文件。[动态模型采集模块](../models/dynamic/capture/README.md)决定每轮日志何时清空、进程何时停止、快照和雷达数据何时采集。用例仍使用框架注入的设备。

新模型可以注入自己的动作包装器。只有读取底层控件时才取 UIAutomator 对象，点击、返回等动作仍经注入的设备执行。

## 如何决定是否拆分

1. **先放在已有能力里。** 例如新增等待条件先复用 PageWaiter 的轮询。只做一次读取的方法放到设备能力中。持续监测整段时间的业务要求不能简化成首次命中即返回。
2. **有独立变化原因再拆。** 只有一种轮询实现时保留私有方法。设备后端、厂商配置和操作能力变化原因不同，保留现有分层。不要为每个方法增加一个目录或把所有模块集中到一个入口类。
3. **按实际需求演进。** 如果公司内网和本地需要切换 OCR、弹窗服务，先让地址、超时和调用权限可配置。出现第二种识别实现后再评估独立后端。
4. **使用包的公开入口。** 等待器从 `exfw.aw.verify` 导入 `PageWaiter`，弹窗识别与处理从 `exfw.aw.popup` 导入 `PopupDetector` 和 `PopupHandler`。原动态模型的两个转发模块已移除。旧 CommonWaiter 复用同一套等待逻辑，保留历史模板插值和缩放参数。

## 新增 API 的验证

已有公开类增加方法时，补齐方法签名与用途说明。新类准备好供用例使用时，在类体内声明访问路径，例如 `__case_api__ = "self.device.apps"`。这条声明只让 MCP 发现方法，设备或模型本身仍需提供该对象。未声明的类保持内部使用。模型包装和多场景替代见[维护脚本入口](../../../docs/ai/README.md#维护脚本入口)。

在工程根目录离线验证，不需要手机。

```powershell
.\.venv\Scripts\python.exe tools/api/check.py
.\.venv\Scripts\python.exe -m pytest -q tools/aw tools/api
```
