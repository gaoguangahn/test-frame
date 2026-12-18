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
- find_elements 在本轮可见节点中按属性、父节点或编号过滤。返回 total，默认每页 40 条，用 offset 翻页。detail=true 增加状态和层级。摘要中的组合文字不一定是可用定位，查看节点真实属性。keyword 在 text、description、resource_id 任一属性内忽略大小写查找，text_contains 仅查文本。滚动后用新编号重新查询。
- get_screenshot 默认返回长边最多 1440 像素的 JPEG 预览。看不清细节时用 full_size=true 返回同一帧的全尺寸 PNG。保留驱动返回的图像分辨率，无法恢复采集端已压缩的细节。两种输出都在请求时编码，共用本轮已遮挡识别到的密码区域的画面，不重新向设备抓图。控件和截图依次采集，动画中可能有差异，必要时重新 observe。
- click、long_click 支持 element_id 或 point。click_point 和 bounds 为 0 到 1000 的千分坐标，point_px 为实际像素。input_text 替换聚焦框内容。swipe 使用手指方向。导航有 home、back 和 open_multitask。start_pkg 和 stop_app 需要明确包名。
- 动作后等待 1 秒，再返回 before_activity、after_activity 和新观察 after。旧 observation_id 随即失效。若返回 observation_error，先 observe 再决定是否重试。一次仅保留最近快照，无历史归档。

## 按需复用模型封装

在连接手机前即可调用 `list_actions`，按 model 过滤。例如 `{"model":"display"}`。结果给出 action、script_method、说明和参数 JSON Schema。通用模型没有额外声明时仍可使用基础设备工具。查询不会操作手机。

仅在需要确认真实页面时连接设备。例如通过 call_action 进入显示设置：

```json
{"observation_id":"obs_1","action":"display.open_display_settings","args":{}}
```

把 obs_1 换成当前编号。核对 after 的页面内容和 Activity，确认到达后用新编号继续 find_elements。仅在落点正确时复用脚本调用 `self.display.open_display_settings()`，不用重写内部的启动、滚动和点击。回执描述整个封装的前后状态，不代表内部每一次跳转。部分方法会改变设备状态，按需操作并恢复。交给 pytest 前先 disconnect_device，正式执行结束后如需进一步排查再重连。

## 编写与扩展

- 从[框架入口](../../skills/generate-case/references/framework.md)选择模型，再阅读 [通用](../../src/exfw/models/generic/CASE_GUIDE.md)、[动态](../../src/exfw/models/dynamic/CASE_GUIDE.md) 或 [显示](../../src/exfw/models/display/CASE_GUIDE.md) 的规范和相关示例。新模型在自己的目录维护 CASE_GUIDE.md 与 examples/。
- 仅当需要直接探索场景时，参考 [显示操作声明](../../src/exfw/models/display/actions.py) 增加模型的 actions.py。SCRIPT_OBJECT 是脚本访问路径，ACTIONS 只列显式开放的实例方法，bind(driver) 使用借来的当前驱动创建临时对象。不要在导入时连接设备或加载正式测试环境，避免打开需要跨调用管理的采集服务。
- 操作应支持关键字参数，提供完整类型、默认值和说明。调用只返回操作依据与新观察，不转发方法返回值。仅开放单次完成、无需跨调用保存状态的操作。修改清单后重启 MCP。

### 场景方法如何判定成功

- 明确前置条件、预期页面或状态、可能的副作用。只为到达目标时可优先直达，测试指定入口时提供保留该路径的选项，或让调用方分步操作。
- 由场景方法确认实际结果。导航核对页面特征，状态变更核对读回值。限定等待时间与查找次数。点击返回、命令发出或 Activity 变化本身都不足以确认成功。
- 未达目标时抛出含实际落点或状态的异常。不要吞掉断连错误或自动重放可能已生效的操作。用模拟设备覆盖正常到达、误入、超时和可恢复路径。
