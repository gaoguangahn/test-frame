# EXFW 的 Hindsight 接入

## 首次启用

适用于获准使用外部模型处理的脱敏测试工作区。本机 Hindsight 1.4.1 用 DeepSeek 提取和归纳，嵌入和重排在本地运行。查询和写入都应视作可能外发。过滤只能降低风险，不能辨认所有机密或个人信息。涉及公司内部材料的工作区请先配置获准的内网模型和服务。

1. 从仓库根目录启动客户端。需要 uv 和本项目的 .venv，沿用设备 MCP 的环境。参考同级 hindsight-pilot 目录中的部署说明启动服务，核对[本机健康检查](http://127.0.0.1:18888/health)和既有试点库。Hook 不负责启动服务。
2. 在允许自动处理这批材料的电脑上，使用 PowerShell 7 在项目根执行下列命令。新库或规范更新时应用一次配置。最后一行在本机启用，文件已忽略，不随 Git 分发。

```powershell
$uri = 'http://127.0.0.1:18888/v1/default/banks/exfw-pilot/config'
$bank = Invoke-RestMethod -NoProxy -MaximumRedirection 0 -Uri $uri -ErrorAction Stop
if ($bank.bank_id -ne 'exfw-pilot' -or $bank.config.recall_budget_function -ne 'fixed') {
    throw '请先核对试点库与预算配置'
}
$null = Invoke-RestMethod -NoProxy -MaximumRedirection 0 -Method Patch -Uri $uri `
    -ContentType 'application/json;charset=utf-8' -InFile tools/hindsight/pilot-bank.json -ErrorAction Stop
Set-Content tools/hindsight/bank.local exfw-pilot -Encoding utf8
```

3. 在 Codex CLI 里用 `/hooks` 审核 [.codex/hooks.json](../../.codex/hooks.json) 的 UserPromptSubmit 和 Stop。信任仓库后仍需核对 Hook 信任状态。Claude Code 请检查 [.claude/settings.json](../../.claude/settings.json) 中对应的项目 Hook 是否已启用。配置变更后重开会话，核对回执。
4. 照常生成和调试，无需专用启动器或提示模型操作记忆。临时关闭可在启动客户端前设置 `$env:EXFW_HINDSIGHT_OFF='1'`，恢复时移除该环境变量。长期停用可移走 bank.local。单轮需求明确写“不要记忆”也会跳过该轮。已启用的工作区可在启动客户端时用进程环境变量 `EXFW_HINDSIGHT_BANK` 指定隔离测试库，仍只允许本机 exfw 库。以上开关只影响本项目 Hook。

## 工作方式

[hook.py](hook.py) 只连接 127.0.0.1:18888 的指定 exfw 库，绕过系统代理并拒绝重定向。服务端管理凭据。召回 HTTP 超时 3.5 秒，异步提交 HTTP 超时 2 秒，宿主命令上限 5 秒。服务异常时照常执行原任务，不自动重发或离线补写。

- **提交需求**。Hook 识别生成或调试任务，跳过可识别的纯规范讨论。脱敏后移除明确的执行、工具及交付说明。查询和保存复用最多 1,024 字符的业务摘要，单句不设长度上限。短期追问带上同会话场景。只说“继续”或“重试”时沿用上下文，不重复召回。
- **按场景召回**。原生 recall 同时检索 observation、experience 和 world。启用 `prefer_observations`，命中归纳结论时由 Hindsight 去掉对应来源事实。按服务端相关性顺序去重，最多注入 3 条完整经验，含提示和换行共 640 字符。放不下的整条跳过，继续看下一条。没有合适的经验时不注入。使用 low、480 个候选事实 token 和本机重排阈值 0.7。
- **本轮结束**。Stop 通过宿主提供的 `transcript_path` 读取这一轮，不扫描目录，不监听工具。 [transcript.py](transcript.py) 校验文件位置、会话和轮次，从尾部最多读取 8 MiB、12,000 行。Codex 使用本轮 turn_id，CLI 验收应保留会话文件。Claude Code 按主会话最新用户消息和提交时间确认边界。路径缺失、范围不确定或格式不支持时，沿用最终答复和已有结果证据。
- **提交范围**。[turn_capture.py](turn_capture.py) 只摘取排错说明、查询落空或点按失败后紧接的尝试、脚本定位替换和测试异常。排错过程最多 8,192 字符，答复摘录最多 4,096 字符。业务摘要、过程或答复超过各自上限时保留首尾，可能遗漏中间内容。没有排错线索、用户纠正或特殊发现时跳过，不提交常规动作序列、完整脚本、控件树、截图或原始日志。工具成功只说明调用完成。文本筛选可能误判，不能保证识别所有经验或敏感信息。
- **执行证据**。从本轮 pytest 输出和最终答复明确引用的结果路径或“调试输出目录”提取线索。[evidence.py](evidence.py) 仅检查仓库 outputs、artifacts 下的本轮结果文件，提取轮次、结果计数、会话状态、失败阶段和标准异常名。缺少可关联的结果时标记未验证，仍允许记录纠正、失败和探索经验。
- **自动提交**。每轮采用唯一的 operation_id、document_id 和异步 Retain 请求。提取规范要求只保留能帮助下次判断或修复的经验。已提交的文档即使提取出零条事实仍会留在库中。
- **后台整理**。[pilot-bank.json](pilot-bank.json) 用 `retain_mission` 定义提取范围，用 `observations_mission` 按具体问题合并证据、保留条件和验证边界。开启自动归纳和 concise 提取。固定预算下 low 的候选宽度为 20。库级配置对后续处理生效，不重建旧文档。回退时仅恢复修改字段。经验只提供线索，以本次需求、源码和现场为准。

`.ai-memory/hindsight/receipts.jsonl` 记录时间、事件、库、操作号和结果。命中时另记最终注入条目的 SHA-256 摘要，便于与测试库事实核对，不写查询或注入正文。empty 或 hit 表示召回结果，skipped 表示本轮未发现值得提交的内容且没有调用 retain，accepted 只表示受理，可向同一库查询 `GET /operations/{operation_id}` 核实完成状态。无回执先检查本机开关、宿主信任和服务。该目录也短暂保存按库与会话隔离的任务摘要，追问有效期 30 分钟，新任务启动时清理超过 4 小时的会话缓存。不会加载旧知识文件。

## 可选的人工排查

[启动器](start.ps1) 仅在需要直接排查单库 MCP 时使用。PowerShell 7.3 以上运行 `.\tools\hindsight\start.ps1 codex` 或 `.\tools\hindsight\start.ps1 claude`，退出后恢复环境。它对官方 coding-agents 0.10.1 设置 HINDSIGHT_DISABLE_HOOKS，项目 Hook 有单独开关。勿重复提交。另见 [Codex 配置片段](codex.config.example.toml)和 [Claude 配置示例](claude.mcp.example.json)。

[官方 coding-agents](https://github.com/hindsightai/hindsight/tree/main/hindsight-integrations/coding-agents) 能从转录保留普通消息。当前外部模型试点仅启用上述项目 Hook，避免全量采集和重复提交。若以后在获准的内网使用该插件，应先关闭项目侧重复采集。现有 Hook 固定为本机试点，另一台电脑上的回环地址不会自动指向同一服务。公司部署需另行接入鉴权、HTTPS 和共享库。

## 验收

见[历史服务实测](validation.md)，其中结论只对应记录时的实现与配置。当前离线回归在仓库根运行 `.\.venv\Scripts\python.exe -m pytest -q tools/hindsight -p no:cacheprovider`，使用现有环境，不启动服务、不连接手机、不访问网络或本机库。覆盖场景目标保留、MCP 混合业务句、原生归纳优先与上下文预算、纠正与失败、无经验跳过、长答复位置变化和脱敏边界。Windows 未授权创建符号链接时，真实符号链接用例跳过，模拟解析越界仍执行。规模验证在同级目录有试点服务时用下列命令；本轮未运行它。每次默认创建一个独立合成库。

```powershell
..\hindsight-pilot\.venv\Scripts\python.exe tools\hindsight\scale_check.py --thresholds 0.4 0.5
```
