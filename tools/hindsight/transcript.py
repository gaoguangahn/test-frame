"""Bounded, local-only host transcript reader. Unknown boundaries fail closed.

Only ``event.transcript_path`` is opened; no discovery, writes, or network calls.
Returned records are raw internal material; callers own redaction and summarizing.
"""
from __future__ import annotations

from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import stat


MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 12000
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_SERVERS = {"exfw-device", "exfw_device"}
_CONTEXT = ("<environment_context>", "<permissions instructions>", "<guardian_context_omission",
            "# AGENTS.md instructions", "<system-reminder>")


def _plain(path):
    # Windows junctions and other reparse points must not bypass the host root.
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("linked transcript path")
    return path


def _path(event):
    value, session = event.get("transcript_path"), event.get("session_id")
    if not isinstance(value, str) or not value or not isinstance(session, str) or not _ID.fullmatch(session):
        raise ValueError("missing host path or session")
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("absolute host path required")
    for host, setting, default in (("codex", "CODEX_HOME", ".codex"),
                                   ("claude", "CLAUDE_CONFIG_DIR", ".claude")):
        root = Path(os.environ.get(setting) or Path.home() / default).absolute()
        try:
            parts = path.relative_to(root).parts
        except ValueError:
            continue
        if host == "codex":
            valid = (len(parts) == 5 and parts[0] == "sessions"
                     and re.fullmatch(r"\d{4}", parts[1]) and re.fullmatch(r"\d{2}", parts[2])
                     and re.fullmatch(r"\d{2}", parts[3]) and parts[4].startswith("rollout-")
                     and parts[4].endswith("-" + session + ".jsonl"))
        else:
            valid = (len(parts) == 3 and parts[0] == "projects"
                     and parts[2] == session + ".jsonl")
        if valid:
            return host, _plain(path)
    raise ValueError("not a host session path")


def _backwards(stream, end):
    """The dryrun reader's reverse JSONL scan, with a strict byte/row budget."""
    rest, consumed, count = b"", 0, 0
    while end and consumed < MAX_BYTES:
        size = min(end, 65536, MAX_BYTES - consumed)
        end -= size
        consumed += size
        stream.seek(end)
        lines = (stream.read(size) + rest).split(b"\n")
        rest = lines[0]
        for line in reversed(lines[1:]):
            if line.strip():
                count += 1
                if count > MAX_ROWS:
                    raise ValueError("row budget exceeded")
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("invalid row")
                yield row
    if end:
        raise ValueError("no boundary within budget")
    if rest.strip():
        row = json.loads(rest)
        if not isinstance(row, dict):
            raise ValueError("invalid row")
        yield row


def _blocks(message):
    content = message.get("content", [])
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _text(message):
    return "\n".join(b["text"] for b in _blocks(message)
                     if b.get("type") in ("text", "Text", "input_text", "output_text")
                     and isinstance(b.get("text"), str) and not b["text"].lstrip().startswith(_CONTEXT))


def _args(value):
    value = json.loads(value) if isinstance(value, str) else value
    return value if isinstance(value, dict) else {}


def _mcp_name(name):
    if not isinstance(name, str):
        return None
    name = name.removeprefix("functions.")
    for server in _SERVERS:
        prefix = "mcp__" + server + "__"
        if name.startswith(prefix) and name[len(prefix):]:
            return name[len(prefix):]
    return None


def _status(value, result):
    if value in ("failed", "error", "cancelled") or isinstance(result, dict) and result.get("isError"):
        return "failed"
    if value in ("success", "succeeded", "completed"):
        return "success"
    return "unknown"


def _command(command, output="", code=None):
    if isinstance(command, list) and all(isinstance(c, str) for c in command):
        command = " ".join(command)
    if not isinstance(command, str):
        command = ""
    if isinstance(output, str):
        try:
            obj = json.loads(output)
            if isinstance(obj, dict):
                output = obj
        except ValueError:
            pass
    if isinstance(output, dict):
        code = output.get("exit_code", (output.get("metadata") or {}).get("exit_code", code))
        output = output.get("output", output.get("aggregated_output", ""))
    return {"kind": "command", "command": command,
            "output": output if isinstance(output, str) else "",
            "exit_code": code if type(code) is int else None}


def _codex(rows):
    rows = list(rows)
    events, fallback, calls, completed, messages = [], [], {}, set(), set()
    # Prefer native completed items; use response_item records only as a fallback.
    for index, row in enumerate(rows):
        p = row.get("payload") or {}
        if row.get("type") != "event_msg":
            continue
        kind, record = p.get("type"), None
        item = p.get("item") or {}
        if kind == "item_completed":
            tag = item.get("type")
            if tag in ("UserMessage", "AgentMessage"):
                role = "user" if tag == "UserMessage" else "assistant"
                text = _text(item) or (item.get("text") if isinstance(item.get("text"), str) else "")
                record = {"kind": role, "text": text} if text and not text.lstrip().startswith(_CONTEXT) else None
                if record:
                    messages.add((role, text))
            elif tag == "CommandExecution":
                record = _command(item.get("command"), item.get("aggregated_output", ""), item.get("exit_code"))
            elif tag == "McpToolCall" and item.get("server") in _SERVERS and isinstance(item.get("tool"), str):
                result = item.get("result")
                if result is None and item.get("error") is not None:
                    result = item["error"]
                record = {"kind": "mcp", "name": item["tool"], "args": _args(item.get("arguments") or {}),
                          "result": result if isinstance(result, (dict, list, str)) else "",
                          "status": _status("failed" if item.get("error") else item.get("status"), result)}
            elif tag == "FileChange" and item.get("status") not in ("failed", "cancelled", "declined"):
                changes = item.get("changes") or []
                changes = changes.values() if isinstance(changes, dict) else changes
                patch = "\n".join(c.get("diff") or c.get("unified_diff") or ""
                                  for c in changes if isinstance(c, dict))
                record = {"kind": "edit", "patch": patch} if patch else None
            if record:
                completed.add(item.get("call_id") or item.get("id"))
        elif (kind in ("user_message", "agent_message") and isinstance(p.get("message"), str)
              and p.get("channel") in (None, "final", "commentary")):
            role = "user" if kind == "user_message" else "assistant"
            fallback.append((index, {"kind": role, "text": p["message"]}))
        if record:
            events.append((index, record))
    for index, row in enumerate(rows):
        p = row.get("payload") or {}
        if row.get("type") != "response_item":
            continue
        kind, record = p.get("type"), None
        if (kind == "message" and p.get("role") in ("user", "assistant")
                and p.get("channel") in (None, "final", "commentary")):
            text = _text(p)
            if text:
                fallback.append((index, {"kind": p["role"], "text": text}))
        elif kind in ("function_call", "custom_tool_call"):
            name, call_id = p.get("name", "").removeprefix("functions."), p.get("call_id")
            if not call_id or call_id in completed:
                continue
            short = _mcp_name(name)
            if short:
                record = {"kind": "mcp", "name": short, "args": _args(p.get("arguments") or {}),
                          "result": "", "status": "unknown"}
            elif name in ("exec_command", "shell_command", "shell"):
                args = _args(p.get("arguments") or {})
                record = _command(args.get("cmd") or args.get("command"))
            elif name == "apply_patch":
                raw = p.get("input", p.get("arguments", ""))
                if isinstance(raw, str):
                    record = {"kind": "edit", "patch": raw}
            if record:
                calls[call_id] = record
                fallback.append((index, record))
        elif kind in ("function_call_output", "custom_tool_call_output") and p.get("call_id") in calls:
            record = calls[p["call_id"]]
            if record["kind"] == "mcp":
                output = p.get("output", "")
                record["result"] = output if isinstance(output, (dict, list, str)) else ""
                record["status"] = _status(None, output)
            elif record["kind"] == "command":
                record.update(_command(record["command"], p.get("output", "")))
            elif record["kind"] == "edit":
                output = p.get("output")
                if not isinstance(output, str) or re.search(r"error|failed|rejected|declined|cancelled", output, re.I):
                    record["patch"] = ""
    for index, record in fallback:
        if record["kind"] in ("user", "assistant"):
            key = record["kind"], record["text"]
            if key in messages or record["text"].lstrip().startswith(_CONTEXT):
                continue
            messages.add(key)
        events.append((index, record))
    return [r for _, r in sorted(events, key=lambda pair: pair[0])]


def _claude_start(row):
    parts = _blocks(row.get("message") or {})
    return (row.get("type") == "user" and not row.get("isMeta")
            and any(p.get("type") == "text" for p in parts)
            and not any(p.get("type") == "tool_result" for p in parts))


def _claude(rows):
    records, calls = [], {}
    for row in rows:
        for block in _blocks(row.get("message") or {}):
            kind, record = block.get("type"), None
            if kind == "text" and not row.get("isMeta"):
                text = block.get("text")
                if isinstance(text, str) and text and not text.lstrip().startswith(_CONTEXT):
                    record = {"kind": row["type"], "text": text}
            elif kind == "tool_use" and row["type"] == "assistant":
                name, args = block.get("name", ""), block.get("input") or {}
                short = _mcp_name(name)
                if short:
                    record = {"kind": "mcp", "name": short, "args": _args(args), "result": "", "status": "unknown"}
                elif name in ("Bash", "PowerShell"):
                    record = _command(args.get("command"))
                elif name in ("Edit", "Write", "MultiEdit"):
                    edits = args.get("edits") or [args]
                    patch = "\n".join(sign + line for edit in edits
                                      for key, sign in (("old_string", "-"), ("new_string", "+"), ("content", "+"))
                                      for line in edit.get(key, "").splitlines())
                    record = {"kind": "edit", "patch": patch}
                if record and block.get("id"):
                    calls[block["id"]] = record
            elif kind == "tool_result" and block.get("tool_use_id") in calls:
                previous = calls[block["tool_use_id"]]
                content = block.get("content", "")
                if previous["kind"] == "mcp":
                    previous.update(result=content if isinstance(content, (dict, list, str)) else "",
                                    status="failed" if block.get("is_error") else "success")
                elif previous["kind"] == "command":
                    previous["output"] = _text(block)
                    code = block.get("exit_code")
                    previous["exit_code"] = code if type(code) is int else None
                elif previous["kind"] == "edit" and block.get("is_error"):
                    previous["patch"] = ""
            if record:
                records.append(record)
    return records


def read_turn(event: dict, task: dict) -> list[dict]:
    """Return chronological events for the current host turn, or [] on uncertainty.

    Codex requires event.turn_id (matching task.turn/task.turn_id when present).
    Claude requires the latest main-session user boundary within five seconds of
    task.since (the UserPromptSubmit UNIX time). Session IDs always must match.
    """
    try:
        host, path = _path(event)
        session, rows = event["session_id"], []
        if task.get("session_id", session) != session:
            return []
        with path.open("rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or not os.path.samestat(info, _plain(path).stat()):
                return []
            if host == "codex":
                head = stream.readline(65537)
                if len(head) > 65536:
                    return []
                meta = json.loads(head)
                payload = meta.get("payload") or {}
                source = payload.get("source")
                if meta.get("type") != "session_meta" or payload.get("id") != session or isinstance(source, dict) or source == "subagent":
                    return []
                turn = event.get("turn_id")
                if not isinstance(turn, str) or not turn or task.get("turn_id", task.get("turn", turn)) != turn:
                    return []
            for row in _backwards(stream, info.st_size):
                if host == "codex":
                    payload = row.get("payload") or {}
                    if row.get("type") == "event_msg" and payload.get("type") == "task_started":
                        return _codex(reversed(rows)) if payload.get("turn_id") == turn else []
                    if row.get("type") in ("event_msg", "response_item"):
                        if payload.get("turn_id") not in (None, turn):
                            return []
                        rows.append(row)
                elif row.get("type") in ("user", "assistant") and not row.get("isSidechain"):
                    if row.get("sessionId") != session:
                        continue
                    rows.append(row)
                    if _claude_start(row):
                        since = task.get("since")
                        if type(since) not in (int, float) or not math.isfinite(since):
                            return []
                        started = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
                        if started.tzinfo is None or abs(started.timestamp() - since) > 5 or not row.get("uuid"):
                            return []
                        if event.get("turn_id") and event["turn_id"] != row["uuid"]:
                            return []
                        return _claude(reversed(rows))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return []
    return []
