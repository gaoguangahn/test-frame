# 在 exfw 工作区生成安卓用例

用户的 Agent 负责理解描述、决定何时操作设备、整理证据和写代码。本地 MCP 只连接 ADB 和框架驱动，没有远端探索服务、模型密钥或独立推理循环。工具结果会进入用户所选 Agent 的上下文，使用测试设备并避免展示敏感信息。

## 克隆后首次使用

1. 确认本机有 uv，首次启动能访问依赖源。真机探索需要开启 USB 调试并授权电脑，可用 `adb devices` 确认。
2. 用 Codex 或 Claude Code 打开包含 pyproject.toml 的框架根目录。Codex 需信任该项目，Claude Code 按提示确认启用项目 MCP。
3. 在新对话中使用 Codex 的 `$generate-case` 或 Claude Code 的 `/generate-case`。两个项目入口共用[生成指引](../../skills/generate-case/SKILL.md)，无需复制文件。

项目已包含 .codex/config.toml 和 .mcp.json。客户端启动 exfw-device 时，uv 在项目 .venv 中自动准备框架和 MCP 依赖。无需手动启动服务或配置模型密钥。首次下载较慢导致客户端超时时，可在根目录执行 `uv sync --extra mcp --no-dev --inexact` 后重新加载项目。

## 首次试用

先让 Agent 调用 list_devices 确认发现设备。然后可以这样提需求：

> 按 skills/generate-case/SKILL.md 生成性能动态模型脚本。从桌面打开设置，进入蓝牙页面，验证蓝牙开关存在，返回桌面。需要时在测试手机上找控件，不改变蓝牙状态，不运行生成的脚本。

## 工具边界

- 每个进程绑定一台手机。connect_device 和 observe 返回 observation_id、前台包名、Activity、屏幕像素尺寸、最多 40 个交互控件和部分页面文字。多台手机显式选择 serial。disconnect_device 释放连接，进程退出也会清理。
- find_apps 按包名片段查已安装包，图标名从桌面快照确认。
- find_elements 在本轮可见节点中按属性、父节点或编号过滤。返回 total，默认每页 40 条，用 offset 翻页。detail=true 增加状态、层级和 locator_candidates，返回整轮可见树唯一的最短属性组合，可选一组作为点击 args。摘要中的组合文字不一定是可用定位，查看节点真实属性。keyword 在 text、description、resource_id 任一属性内忽略大小写查找，text_contains 仅查文本。滚动后用新编号重新查询。
- get_screenshot 默认返回长边最多 1440 像素的 JPEG 预览。看不清细节时用 full_size=true 返回同一帧的全尺寸 PNG。保留驱动返回的图像分辨率，无法恢复采集端已压缩的细节。两种输出都在请求时编码，共用本轮已遮挡识别到的密码区域的画面，不重新向设备抓图。控件和截图依次采集，动画中可能有差异，必要时重新 observe。
- 设备和模型动作统一通过 call_action 调用。执行前检查编号和参数，发出动作后旧快照失效。默认等待 1 秒后返回 before_activity、after_activity 与新观察 after。遇到 observation_error 或动作结果不确定时先 observe，避免重复操作。

## 从脚本需要的信息出发

已知框架方法和日志格式足以实现的用例可直接编写。遇到未确认的 UI 路径、定位或状态时，先看适用的现场证据，缺失时在授权设备上核实。用户描述的业务名不一定等于控件文本。只运行必要的设备操作，正式试跑需要用户要求。

`list_actions(model="display")` 离线返回公共设备方法。省略 model 可查看全部。每项包含 action、script_method、说明和参数 Schema。下面是三次 call_action 的示意请求，实际使用时用当前 observation_id。

```json
{"observation_id":"obs_1","action":"device.start_pkg","args":{"package_name":"com.android.settings"}}
```

确认设置首页存在唯一的“显示和亮度”入口后点击。

```json
{"observation_id":"obs_2","action":"device.click","args":{"text":"显示和亮度"}}
```

确认 after 的实际页面。若 find_elements 查到唯一的“屏幕刷新率”导航入口，再按控件属性尝试点击。

```json
{"observation_id":"obs_3","action":"device.click","args":{"text":"屏幕刷新率"}}
```

脚本可复用 `self.device.start_pkg` 和两次 `self.device.click`。按真实界面补充等待、选项提取和断言。脚本直接使用框架，不能依赖 MCP。交接 pytest 前先断开设备。

### 旧工具迁移

原有独立动作工具已移除。MCP 名称和启动方式不变，更新后重启 MCP 并刷新工具列表。以下名称均放在 call_action 的 action 参数中。

| 原工具 | 新方法 | 参数说明 |
|---|---|---|
| click、long_click | device.click、device.long_click | text、description、resourceId 可组合，需唯一匹配。也可单独传 element_id 或 point_1000 按坐标点击。duration 为长按秒数 |
| input_text | device.replace_focused_text | text 替换聚焦框原文，回执 args 省略内容。新界面仍可能显示输入文本 |
| swipe | device.slide 或 dynamic.swipe | direction 为手指方向，times 为次数，interval 为秒。动态脚本应用内滑动用后者 |
| home、back、open_multitask | device.home、device.back、device.open_multitask | method 默认 key，也可传 swipe |
| start_pkg、stop_app | device.start_pkg、device.stop_app | package_name 为已确认的包名 |

查询用 resource_id，调用框架传 resourceId。按属性点击时复用 args 中的选择器。按临时编号或千分坐标点击、长按时，args.point 保留实际屏幕像素，script_args 提供回放参数（比例 point 及显式传入的 duration）。在 Python 中将 point 数组改为元组。

## 编写与扩展

- 从[框架入口](../../skills/generate-case/references/framework.md)选择模型，再阅读 [通用](../../src/exfw/models/generic/CASE_GUIDE.md)、[动态](../../src/exfw/models/dynamic/CASE_GUIDE.md) 或 [显示](../../src/exfw/models/display/CASE_GUIDE.md) 的规范和相关示例。新模型在自己的目录维护 CASE_GUIDE.md 与 examples/。
- 仅当需要直接探索场景时，参考 [动态模型操作声明](../../src/exfw/models/dynamic/actions.py) 增加模型的 actions.py。SCRIPT_OBJECT 是脚本访问路径，ACTIONS 只列显式开放的实例方法，bind(driver) 使用借来的当前驱动创建临时对象。不要在导入时连接设备或加载正式测试环境，避免打开需要跨调用管理的采集服务。
- 操作应支持关键字参数，提供完整类型、默认值和说明。调用只返回操作依据与新观察，不转发方法返回值。仅开放单次完成、无需跨调用保存状态的操作。修改清单后重启 MCP。

### 场景方法如何判定成功

- 明确前置条件、预期页面或状态、可能的副作用。只为到达目标时可优先直达，测试指定入口时提供保留该路径的选项，或让调用方分步操作。
- 由场景方法确认实际结果。导航核对页面特征，状态变更核对读回值。限定等待时间与查找次数。点击返回、命令发出或 Activity 变化本身都不足以确认成功。
- 未达目标时抛出含实际落点或状态的异常。不要吞掉断连错误或自动重放可能已生效的操作。用模拟设备覆盖正常到达、误入、超时和可恢复路径。

## 调试已有用例

Codex 用 `$debug-case`，Claude Code 用 `/debug-case`。例如“调试这个用例，若定位有误请修复并复跑，保留原断言”。只分析已有日志时明确说“只分析，不运行”。见[插件和失败现场](debug-case.md)。
