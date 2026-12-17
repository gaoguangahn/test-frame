# 在 exfw 工作区生成安卓用例

用户的 Agent 负责理解描述、决定何时操作设备、整理证据和写代码。本地 MCP 只连接 ADB 和框架驱动，没有远端探索服务、模型密钥或独立推理循环。工具结果会进入用户所选 Agent 的上下文，使用测试设备并避免展示敏感信息。

## 一次性准备

在框架根目录执行 `uv sync --extra mcp`，确认 `adb devices` 能看到已授权的手机。普通框架环境无需安装此扩展。

- Claude Code 可使用根目录的 `.mcp.json`，在工作区确认启用 exfw-device。
- Codex 可在项目的 `.codex/config.toml` 合并下面的配置，信任该工作区后重新加载。命令的工作目录应为框架根目录。

```toml
[mcp_servers.exfw-device]
command = "uv"
args = ["run", "--no-sync", "python", "-m", "exfw.mcp"]
```

在工作区直接引用 [生成指引](../../skills/generate-case/SKILL.md) 即可。希望按名称调用时，将整个 `skills/generate-case` 目录复制到项目的 `.agents/skills/`（Codex）或 `.claude/skills/`（Claude Code）。更新时同步该目录。原有 mobile-case-script 属于另一条流程。

## 首次试用

先让 Agent 调用 list_devices 确认发现设备。然后可以这样提需求：

> 按 skills/generate-case/SKILL.md 生成性能动态模型脚本。从桌面打开设置，进入蓝牙页面，验证蓝牙开关存在，返回桌面。需要时在测试手机上找控件，不改变蓝牙状态，不运行生成的脚本。

## 工具边界

- 每个进程绑定一台手机。connect_device 和 observe 返回 observation_id、前台包名、Activity、屏幕像素尺寸、最多 40 个交互控件和部分页面文字。多台手机显式选择 serial。disconnect_device 释放连接，进程退出也会清理。
- find_elements 在本轮可见节点中按属性、父节点或编号过滤。返回 total，默认每页 40 条，用 offset 翻页。detail=true 增加状态和层级。摘要中的组合文字不一定是可用定位，查看节点真实属性。get_screenshot 返回同轮缓存的 JPEG。控件和截图依次采集，动画中可能有差异，必要时重新 observe。
- click、long_click 支持 element_id 或 point。click_point 和 bounds 为 0 到 1000 的千分坐标，point_px 为实际像素。input_text 替换聚焦框内容。swipe 使用手指方向。导航有 home、back 和 open_multitask。start_pkg 和 stop_app 需要明确包名。
- 动作后等待 1 秒，再返回 before_activity、after_activity 和新观察 after。旧 observation_id 随即失效。若返回 observation_error，先 observe 再决定是否重试。一次仅保留最近快照，无历史归档。
- [编写脚本时可用的方法](capabilities.md)和[性能动态模型规范](dynamic-pnm.md)单独维护。弹窗策略、验证和 Trace 由脚本调用，MCP 不替用户作测试判定。
