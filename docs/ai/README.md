# 在 EXFW 工作区生成和调试用例

Codex 和 Claude Code 的项目入口共用 [generate-case](../../ai/skills/generate-case/SKILL.md) 和 [debug-case](../../ai/skills/debug-case/SKILL.md)。探索、脚本编写、调试和共享经验从[知识索引](../../ai/knowledge/INDEX.md)进入。

## 首次使用

1. 在包含 `pyproject.toml` 的仓库根目录打开项目。Codex 需信任工作区，Claude Code 按提示启用项目 MCP。
2. 确认本机安装了 `uv`。真机探索需要 ADB、手机 USB 调试和本机授权。首次同步较慢时，在项目根目录执行 `uv sync --extra mcp --no-dev --inexact`，再重新加载项目。
3. 新用例使用 Codex 的 `$generate-case` 或 Claude Code 的 `/generate-case`。调试脚本使用 `$debug-case` 或 `/debug-case`。如需真机回放，先按[仓库说明](../../README.md#配置测试床)配置测试床，并核对[测试套入口](../../README.md#运行第一条设备用例)及目标模型的插件要求。

两端的 `.codex/config.toml` 与 `.mcp.json` 都会通过 uv 在本地启动 `exfw-device`。按需查阅[设备探索](../../ai/guides/exploration.md)和[执行及调试产物](../../ai/guides/execution.md)。

例如「用动态模型生成从桌面打开设置、进入蓝牙页面、验证开关存在并返回桌面的用例。需要时可在授权手机上找控件，保持蓝牙状态，这次只生成脚本。」

## 扩展 MCP 动作

MCP 在[服务入口](../../src/exfw/mcp/server.py)明确注册[设备工具](../../src/exfw/mcp/device_tools.py)。每种动作独立声明参数并复用 AW，正式脚本的模型专属方法见[编码索引](../../ai/knowledge/coding/INDEX.md)。新增工具时复用会话的观察与回执流程。升级后重启 MCP，使用[协议测试](../../framework_tests/test_device_mcp.py)核对参数、执行与回执。

## 整理团队知识

用 Codex 的 `$dreaming` 或 Claude Code 的 `/dreaming` 调用[历史复盘](../../ai/skills/dreaming/SKILL.md)。例如「复盘本周百度用例的探索与回放，检查断言是否有效，只给建议」或「根据这次会话和运行结果更新应用知识，给我审核差异」。

按需读取宿主可访问的项目会话及对应运行产物。跨电脑或历史已过期时，可提供脱敏对话片段、脚本或运行目录。团队通过 Git 共享按[编写规范](../../ai/guides/knowledge-writing.md)整理的知识。
