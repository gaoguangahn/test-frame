"""只读取当前任务轮次。宿主的 JSONL 属于内部格式，无法确认边界或调用时跳过。"""

import json
import re
from pathlib import Path

SKILLS = {"generate-case", "debug-case"}
SECRET = re.compile(
    r"""(?ix)(?:bearer\s+|sk-|(?:api[_-]?key|token|password|secret|cookie|密码|密钥)["']?\s*[:=：]\s*["']?)[^\s,;}"']+"""
)


def clean(text):
    text = SECRET.sub("[已隐藏]", text)
    text = re.sub(r"[\w.+-]+@[\w.-]+\.\w+|(?<!\d)1[3-9]\d{9}(?!\d)", "[已隐藏]", text)
    return re.sub(r"[A-Za-z0-9+/=]{180,}", "[二进制省略]", text)


def compact(text, dialogue=False):
    # 不送原始控件树、截图、脚本源码或整段日志。保留短文本和失败线索。
    if not isinstance(text, str):
        return ""
    if dialogue and len(text) > 1200:
        text = text[:550] + "\n[省略]\n" + text[-600:]
    if len(text) > 1200 or re.search(r'"(?:bounds|nodes|elements|image|base64)"|<hierarchy', text):
        text = "\n".join(line for line in text.splitlines()
                         if len(line) < 350 and re.search(
                             r"Error|failed|passed|assert|timeout|activity|失败|异常|超时", line, re.I))
    return clean(text.strip())[:1200]


def backwards(path, end):
    """从本次文件末尾向前读，避免每天反复扫描整场对话。"""
    with path.open("rb") as f:
        rest = b""
        while end:
            size = min(end, 65536)
            end -= size
            f.seek(end)
            lines = (f.read(size) + rest).split(b"\n")
            rest = lines[0]
            for line in reversed(lines[1:]):
                if line.strip():
                    yield json.loads(line)
        if rest.strip():
            yield json.loads(rest)


def blocks(message):
    content = message.get("content", [])
    return [{"type": "text", "text": content}] if isinstance(content, str) else content or []


def claude_start(row):
    if row.get("type") != "user" or row.get("isMeta"):
        return False
    parts = blocks(row.get("message", {}))
    return any(p.get("type") == "text" for p in parts) and not any(
        p.get("type") == "tool_result" for p in parts)


def turns(host, path, session_id):
    """按从新到旧的顺序划分轮次，供 Stop 和手动回放共用。"""
    rows = []
    for row in backwards(path, path.stat().st_size):
        if host == "codex":
            if row.get("type") not in ("event_msg", "response_item"):
                continue
            p = row.get("payload") or {}
            if row.get("type") == "event_msg" and p.get("type") == "task_started":
                if p.get("turn_id"):
                    yield p["turn_id"], row.get("timestamp"), codex(reversed(rows))
                rows.clear()
                continue
        elif row.get("type") in ("user", "assistant"):
            if row.get("isSidechain"):
                continue
            if row.get("sessionId") not in (None, session_id):
                continue
            if claude_start(row):
                rows.append(row)
                if row.get("uuid"):
                    yield row["uuid"], row.get("timestamp"), claude(reversed(rows))
                rows.clear()
                continue
        else:
            continue
        rows.append(row)


def read_turn(host, hook):
    for turn in turns(host, Path(hook["transcript_path"]), hook["session_id"]):
        if host == "claude" or not hook.get("turn_id") or turn[0] == hook["turn_id"]:
            return turn
    return None


def codex(rows):
    """优先读宿主完成事件，某个角色缺少事件时才用模型消息补齐。"""
    skills, parts, tools = set(), [], {}
    roles = {"user": "用户", "assistant": "助手"}
    event_roles = set()

    def message(role, payload, fallback=False):
        for block in blocks(payload):
            if block.get("type") not in ("text", "Text", "input_text", "output_text"):
                continue
            text = (block.get("text") or "").strip()
            if role == "user":
                match = re.match(r"<skill>\s*<name>(generate-case|debug-case)</name>", text)
                if match:
                    skills.add(match[1])
                if text.startswith(("<skill>", "<environment_context>", "<guardian_context_omission",
                                    "<permissions instructions>", "# AGENTS.md instructions")):
                    continue
            if text:
                if not fallback:
                    event_roles.add(role)
                parts.append((role if fallback else roles[role], text))

    def command(cmd):
        if isinstance(cmd, list):
            cmd = " ".join(cmd)
        for skill in SKILLS:
            if (cmd.rstrip().endswith(f"# exfw:{skill}")
                    and f"ai/skills/{skill}/SKILL.md" in cmd.replace("\\", "/")):
                skills.add(skill)
        return re.search(r"\bpytest\b", cmd)

    def output(name, result):
        if isinstance(result, dict):
            result = result.get("content", [])
        if isinstance(result, list):
            for block in result:
                if isinstance(block, dict) and block.get("type") == "text":
                    parts.append((name, block.get("text")))
        elif isinstance(result, str):
            parts.append((name, result))

    for row in rows:
        p = row.get("payload") or {}
        kind = p.get("type")
        if row.get("type") == "event_msg":
            if kind in ("user_message", "agent_message") and p.get("message"):
                role = "user" if kind == "user_message" else "assistant"
                message(role, {"content": p["message"]})
            elif kind == "item_completed":
                item = p.get("item") or {}
                tag = item.get("type")
                if tag in ("UserMessage", "AgentMessage"):
                    message("user" if tag == "UserMessage" else "assistant", item)
                elif tag == "CommandExecution" and command(item.get("command") or ""):
                    output("pytest", item.get("aggregated_output"))
                elif tag == "McpToolCall" and item.get("server") in ("exfw-device", "exfw_device"):
                    name = "exfw-device." + item.get("tool", "")
                    parts.append((name, json.dumps(item.get("arguments"), ensure_ascii=False)))
                    output(name, item.get("result"))
            continue
        if row.get("type") != "response_item":
            continue
        if kind == "message" and p.get("role") in roles:
            message(p["role"], p, fallback=True)
        elif kind == "function_call":
            name = p.get("name", "")
            args = p.get("arguments") or "{}"
            if name in ("exec_command", "shell_command", "shell"):
                try:
                    obj = json.loads(args) if isinstance(args, str) else args
                except ValueError:
                    continue
                if command(obj.get("cmd") or obj.get("command") or ""):
                    tools[p.get("call_id")] = "pytest"
            elif "exfw-device" in name or "exfw_device" in name:
                tools[p.get("call_id")] = name
                parts.append((name, args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)))
        elif kind == "function_call_output" and p.get("call_id") in tools:
            output(tools[p["call_id"]], p.get("output"))
    return skills, [(roles.get(role, role), text) for role, text in parts if role not in event_roles]


def claude(rows):
    skills, parts, tools = set(), [], {}
    for row in rows:
        for b in blocks(row["message"]):
            kind = b.get("type")
            if kind == "text":
                text = b.get("text", "")
                if row["type"] == "user":
                    match = re.match(
                        r"\s*(?:<command-message>[^<]*</command-message>\s*)?"
                        r"<command-name>/(generate-case|debug-case)</command-name>", text)
                    if match:
                        skills.add(match[1])
                    if row.get("isMeta"):
                        continue
                parts.append((row["type"], text))
            elif kind == "tool_use":
                name, args = b.get("name", ""), b.get("input", {})
                if name == "Skill" and args.get("skill") in SKILLS:
                    skills.add(args["skill"])
                elif "exfw-device" in name or "exfw_device" in name:
                    tools[b["id"]] = name
                    parts.append((name, json.dumps(args, ensure_ascii=False)))
                elif name in ("Bash", "PowerShell") and re.search(r"\bpytest\b", args.get("command", "")):
                    tools[b["id"]] = "pytest"
            elif kind == "tool_result" and b.get("tool_use_id") in tools:
                for item in blocks(b):
                    parts.append((tools[b["tool_use_id"]], item.get("text")))
    return skills, parts


def digest(parts):
    dialogue = {"user", "assistant", "用户", "助手"}
    lines = [f"{role}: {s}" for role, raw in parts if (s := compact(raw, role in dialogue))]
    text = "\n".join(lines)
    return text if len(text) <= 12000 else text[:3000] + "\n[中间省略]\n" + text[-8900:]
