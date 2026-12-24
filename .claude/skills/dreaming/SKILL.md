---
name: dreaming
description: 按用户指定范围复盘 EXFW 生成用例和真机调试的历史会话，提炼经验、审查脚本或根据业务说明补充应用知识。
---

读取并遵循仓库根目录的 `ai/skills/dreaming/SKILL.md`。需要历史对话时使用以下宿主入口。

优先使用当前会话或用户指定的会话记录。已有 Claude Agent SDK 时，用 `list_sessions(directory=项目绝对路径, limit=10)` 筛选，用 `get_session_messages(session_id, directory=项目绝对路径, limit=30, offset=0)` 分页读取，按任务范围调整。用 `parent_tool_use_id` 关联已返回的子任务消息。

没有 SDK 时可在 Claude Code 本地项目记录目录（默认 `~/.claude/projects/` 下对应当前工作区的子目录）按会话 ID 定位 JSONL，先核对工作目录。只提取相关 user、assistant 消息中的正文及配对的 tool_use、tool_result。子任务按对应的 `agent_transcript_path` 或该会话下的 `subagents/` 核对。无需安装依赖或启用 Hook。
