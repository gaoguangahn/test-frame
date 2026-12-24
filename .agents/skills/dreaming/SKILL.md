---
name: dreaming
description: 按用户指定范围复盘 EXFW 生成用例和真机调试的历史会话，提炼经验、审查脚本或根据业务说明补充应用知识。
---

读取并遵循仓库根目录的 `ai/skills/dreaming/SKILL.md`。需要历史对话时使用以下宿主入口。

优先用 Codex 的 `list_threads` 按项目和时间筛选，已知线程 ID 时直接用 `read_thread`。先取少量轮次定位任务，按需分页并用 `includeOutputs=true` 核对相关工具结果。遇到 `subAgentActivity`，沿 `agentThreadId` 读取对应子线程，结合父线程核对用户要求。工具不可用时按共享指南使用现有材料。
