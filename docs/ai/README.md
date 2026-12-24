# 在 EXFW 工作区生成和调试用例

Codex 和 Claude Code 的项目入口共用 [generate-case](../../ai/skills/generate-case/SKILL.md) 和 [debug-case](../../ai/skills/debug-case/SKILL.md)。按任务查[操作指南](../../ai/guides/exploration/GUIDE.md)、[编码规范](../../ai/coding/INDEX.md)和[团队经验](../../ai/knowledge/INDEX.md)。

编写或修复 Python 脚本时，可按任务直达 [Python 用例 API](../../ai/api/INDEX.md)，按模型与任务查方法。维护公开入口后运行 `python ai/api/check.py`。

## 首次使用

1. 在包含 `pyproject.toml` 的仓库根目录打开项目。Codex 需信任工作区，Claude Code 按提示启用项目 MCP。
2. 确认本机安装了 `uv`。真机探索需要 ADB、手机 USB 调试和本机授权。首次同步较慢时，在项目根目录执行 `uv sync --extra mcp --no-dev --inexact`，再重新加载项目。
3. 新用例使用 Codex 的 `$generate-case` 或 Claude Code 的 `/generate-case`。调试脚本使用 `$debug-case` 或 `/debug-case`。如需真机回放，先按[仓库说明](../../README.md#配置测试床)配置测试床，并核对[测试套入口](../../README.md#运行第一条设备用例)及目标模型的插件要求。

两端的 `.codex/config.toml` 与 `.mcp.json` 都会通过 uv 在本地启动 `exfw-device`。按需查阅[设备探索](../../ai/guides/exploration/GUIDE.md)和[执行及调试产物](../../ai/guides/execution.md)。

例如「用动态模型生成从桌面打开设置、进入蓝牙页面、验证开关存在并返回桌面的用例。需要时可在授权手机上找控件，保持蓝牙状态，这次只生成脚本。」

同一 MCP 服务可同时连接多台 Android 设备，单机调用方式不变。主从机协作时按[多设备协作](../../ai/guides/exploration/GUIDE.md#多设备协作)管理各端的观察与连接。

## 扩展 MCP 动作

参数可直接传给 AW 的方法加入[注册清单](../../src/exfw/mcp/registry.py)。只读方法放 `QUERIES`，改变设备状态的动作放 `ACTIONS`。工具签名和默认值取自 AW，动作自动校验观察编号并刷新回执。

需要转换坐标、处理定位或隐藏输入时，在[设备工具](../../src/exfw/mcp/device_tools.py)中适配并在[服务入口](../../src/exfw/mcp/server.py)注册。模型专属方法留给[脚本编码](../../ai/coding/INDEX.md)。更新后重启 MCP，核对参数、执行与回执。

## 可选的异步经验提炼

从仓库根目录启动 Codex 或 Claude Code，先完成上面的 uv 同步。在本机新建 `.ai-memory/memory.ini`（Git 已忽略），使用获准处理项目对话和测试信息的 OpenAI 兼容接口。

```ini
[memory]
enabled = true
base_url = https://example.com/v1
api_key = 替换为自己的密钥
model = 替换为模型名
```

接口需支持 POST /chat/completions 和 json_object。远程使用 HTTPS，回环地址允许 HTTP。未配置或 enabled = false 时不读历史、不发请求。两端重新打开可信工作区，在 /hooks 查看 Stop，Codex 还需审核信任项目 Hook。受宿主版本或组织策略限制时可直接手动复盘。

- 用 `$generate-case`、`$debug-case` 或 Claude Code 的 `/generate-case`、`/debug-case` 发起任务。Stop 在后台只处理本轮有 Skill 调用证据的任务。Codex 识别注入的 Skill 或入口约定的读取标记，Claude 识别斜杠指令或 Skill 工具。普通聊天、Dreaming 和未重新调用 Skill 的追问不继承上轮标记。
- 启用后向配置的模型发送本轮用户和助手文本、筛选后的设备工具与 pytest 摘要，最多约 1.2 万字符。排除图片、思考内容和大段输出，常见密钥做遮盖，但无法保证完全脱敏。请勿在敏感会话启用。跨轮、子任务或截断的证据可在复盘时回查。
- 有事件才写入 `.ai-memory/pending/`。同一轮成功后在 state 留空的 .done 去重，接口失败留 .failed 和来源，检查配置后可让 Dreaming 按来源手动补查。无标记、缺失记录或宿主记录格式不匹配时跳过。Hook 和短期记忆不影响脚本通过判定。
- 第二阶段由当前会话主动执行。仅建议不清理，审核确认后可要求清理已处理事件，未决事项留在本机。

## 回放历史任务，调试提炼效果

在仓库根目录运行。先预览并确认内容适合发送给已配置的模型。

```bash
uv run --no-sync python ai/memory/replay.py list
uv run --no-sync python ai/memory/replay.py run 1 --preview
uv run --no-sync python ai/memory/replay.py run 1
```

默认列出当前项目最近 20 个已识别的任务轮次，可用 `--limit 50` 调整。查找 Codex 的 sessions、archived_sessions 和 Claude Code 的 projects 历史，支持 CODEX_HOME 和 CLAUDE_CONFIG_DIR。每次 list 刷新本地 .ai-memory/replay-index.json，只存定位信息和摘要指纹。序号以最近一次列表为准，内容变化时重新列出。

旧记录没有 Skill 标记时用 `list --all`，再用 `run 1 --skill debug-case --preview`（也可指定 generate-case）。预览无需密钥。去掉 --preview 后才会调用已启用的模型，结果只打印，允许重复试验，不写 pending 和 state。预览仍可能包含敏感内容，请勿直接分享。

## 手动补充应用知识

直接按[应用与场景写法](../../ai/skills/dreaming/references/organization.md#手工补充应用知识)编辑，或在授权的仓库中对 Dreaming 说「根据下面的业务介绍补充应用知识，更新应用目录和场景索引，给我看差异。仅使用这份材料。」可提供名称、别名、包名、用途、角色、页面入口及到达标志，按已知内容填写。

## 整理团队知识

用 Codex 的 `$dreaming` 或 Claude Code 的 `/dreaming` 调用[历史复盘](../../ai/skills/dreaming/SKILL.md)。例如「复盘本周百度用例的探索与回放，检查断言是否有效，只给建议」或「根据这次会话和运行结果更新应用知识，给我审核差异」。

按需读取宿主可访问的项目会话及对应运行产物。跨电脑或历史已过期时，可提供脱敏对话片段、脚本或运行目录。普通成功任务可以不产生任何变更。只有能改变后续决策的经验才按[准入规则](../../ai/skills/dreaming/references/admission.md)筛选，按[知识归属](../../ai/skills/dreaming/references/organization.md)整理。团队审核差异后通过 Git 共享。
