"""Synthetic host files only; never touches real sessions, devices, or networks."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
import uuid

import transcript


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).parent.resolve() / ("transcript-test-" + uuid.uuid4().hex)
        self.root.mkdir()
        self.addCleanup(shutil.rmtree, self.root)
        self.env = patch.dict(os.environ, CODEX_HOME=str(self.root / "codex"),
                              CLAUDE_CONFIG_DIR=str(self.root / "claude"))
        self.env.start()
        self.addCleanup(self.env.stop)
        self.codex = self.root / "codex/sessions/2026/12/29/rollout-2026-12-29-session.jsonl"
        self.claude = self.root / "claude/projects/-test/session.jsonl"
        self.event = {"session_id": "session", "turn_id": "turn", "transcript_path": str(self.codex)}
        self.task = {"turn": "turn", "since": 1800000000.0}
        self.meta = {"type": "session_meta", "payload": {"id": "session", "source": "cli"}}
        self.start = self.row("task_started", turn_id="turn")

    @staticmethod
    def row(kind, **kwargs):
        return {"type": "event_msg", "payload": {"type": kind, **kwargs}}

    @staticmethod
    def response(kind, **kwargs):
        return {"type": "response_item", "payload": {"type": kind, **kwargs}}

    def write(self, rows, path=None):
        path = path or self.codex
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        return path

    def native(self, kind, **kwargs):
        return self.row("item_completed", item={"type": kind, **kwargs})

    def read(self):
        return transcript.read_turn(self.event, self.task)

    def test_codex_native_order_and_preference(self):
        self.write([self.meta, self.row("task_started", turn_id="old"),
                    self.row("agent_message", message="previous turn"), self.start,
                    self.response("message", role="user", content=[{"type": "input_text", "text": "prompt"}]),
                    self.native("UserMessage", content=[{"type": "Text", "text": "prompt"}]),
                    self.response("function_call", call_id="c", name="mcp__exfw_device__tap", arguments='{"x":1}'),
                    self.response("function_call_output", call_id="c", output="fallback"),
                    self.native("McpToolCall", id="c", server="exfw-device", tool="tap",
                                arguments={"x": 1}, result={"content": [{"type": "text", "text": "ok"}]}, status="completed"),
                    self.native("CommandExecution", command="python -m pytest", aggregated_output="1 failed", exit_code=1),
                    self.native("FileChange", changes=[{"path": "x.py", "diff": "-x\n+y"}]),
                    self.native("AgentMessage", content=[{"type": "Text", "text": "done"}]),
                    self.response("message", role="assistant", content=[{"type": "output_text", "text": "done"}])])
        result = self.read()
        self.assertEqual([r["kind"] for r in result], ["user", "mcp", "command", "edit", "assistant"])
        self.assertEqual(result[1]["name"], "tap")
        self.assertEqual(result[1]["status"], "success")
        self.assertEqual(result[2]["exit_code"], 1)
        self.assertEqual(result[3]["patch"], "-x\n+y")

    def test_codex_response_fallback_and_exclusions(self):
        self.write([self.meta, self.start,
                    self.response("message", role="system", content="SECRET_SYSTEM"),
                    self.response("reasoning", content="SECRET_REASONING"),
                    self.response("message", role="assistant", channel="analysis", content="SECRET_ANALYSIS"),
                    self.response("message", role="user", content="<environment_context>SECRET_CONTEXT"),
                    self.row("user_message", message="request"),
                    self.response("function_call", call_id="bad", name="mcp__private__tap", arguments="{}"),
                    self.response("function_call_output", call_id="bad", output="SECRET_TOOL"),
                    self.response("function_call", call_id="cmd", name="functions.exec_command", arguments='{"cmd":"pytest -q"}'),
                    self.response("function_call_output", call_id="cmd", output=json.dumps({"output": "passed", "exit_code": 0})),
                    self.response("function_call", call_id="m", name="mcp__exfw_device__get_ui", arguments={}),
                    self.response("function_call_output", call_id="m", output={"isError": True, "content": "failed"}),
                    self.response("custom_tool_call", call_id="edit", name="apply_patch", input="*** Begin Patch\n*** End Patch"),
                    self.response("message", role="assistant", content="answer")])
        result = self.read()
        self.assertEqual([r["kind"] for r in result], ["user", "command", "mcp", "edit", "assistant"])
        self.assertEqual(result[1], {"kind": "command", "command": "pytest -q", "output": "passed", "exit_code": 0})
        self.assertEqual(result[2]["status"], "failed")
        self.assertNotIn("SECRET", json.dumps(result))

    def test_mixed_events_keep_distinct_attempts_and_exclude_rejected_edits(self):
        self.write([self.meta, self.start,
                    self.response("function_call", call_id="a", name="mcp__exfw_device__click", arguments={"text": "例"}),
                    self.response("function_call_output", call_id="a", output={"isError": True}),
                    self.response("message", role="assistant", channel="commentary", content="点击失败"),
                    self.native("McpToolCall", id="b", server="exfw-device", tool="click",
                                arguments={"text": "例"}, status="completed", result={}),
                    self.response("custom_tool_call", name="apply_patch", call_id="x", input="+text='无效'"),
                    self.response("custom_tool_call_output", call_id="x", output="Error: patch failed"),
                    self.native("FileChange", status="failed", changes=[{"diff": "+text='无效'"}]),
                    self.native("AgentMessage", content="已处理")])
        events = self.read()
        self.assertEqual([r["status"] for r in events if r["kind"] == "mcp"], ["failed", "success"])
        self.assertIn("点击失败", str(events))
        self.assertNotIn("无效", str(events))

    def test_codex_fail_closed_identity_and_boundary(self):
        valid = [self.meta, self.start, self.row("agent_message", message="answer")]
        cases = [valid[1:], [self.meta, valid[-1]],
                 [{"type": "session_meta", "payload": {"id": "other"}}, *valid[1:]],
                 [{"type": "session_meta", "payload": {"id": "session", "source": {"subagent": {}}}}, *valid[1:]],
                 [*valid, self.row("task_started", turn_id="other")],
                 [*valid, self.row("agent_message", message="other", turn_id="other")]]
        for rows in cases:
            self.write(rows)
            self.assertEqual(self.read(), [])
        self.write(valid)
        self.event.pop("turn_id")
        self.assertEqual(self.read(), [])
        self.event["turn_id"] = "wrong"
        self.assertEqual(self.read(), [])

    def claude_row(self, role, content, **kwargs):
        return {"type": role, "sessionId": "session", "uuid": uuid.uuid4().hex,
                "timestamp": datetime.fromtimestamp(self.task["since"], timezone.utc).isoformat(),
                "message": {"content": content}, **kwargs}

    def use_claude(self):
        self.event.pop("turn_id", None)
        self.event["transcript_path"] = str(self.claude)

    def test_claude_association_and_sidechain_exclusion(self):
        self.use_claude()
        rows = [self.claude_row("user", "old", timestamp="2020-01-01T00:00:00Z"),
                self.claude_row("assistant", "old answer"), self.claude_row("user", "request"),
                self.claude_row("assistant", [{"type": "thinking", "thinking": "SECRET_REASONING"},
                    {"type": "tool_use", "id": "a", "name": "mcp__exfw-device__tap", "input": {"x": 1}},
                    {"type": "tool_use", "id": "b", "name": "Bash", "input": {"command": "pytest"}},
                    {"type": "tool_use", "id": "c", "name": "mcp__private__read", "input": {}}]),
                self.claude_row("user", [{"type": "tool_result", "tool_use_id": "b", "content": "command failed", "exit_code": 1},
                                        {"type": "tool_result", "tool_use_id": "a", "is_error": True, "content": [{"type": "text", "text": "no device"}]},
                                        {"type": "tool_result", "tool_use_id": "c", "content": "SECRET_TOOL"}]),
                self.claude_row("assistant", "SECRET_SIDECHAIN", isSidechain=True),
                self.claude_row("assistant", "SECRET_SESSION", sessionId="other"),
                self.claude_row("assistant", "done")]
        self.write(rows, self.claude)
        result = self.read()
        self.assertEqual([r["kind"] for r in result], ["user", "mcp", "command", "assistant"])
        self.assertEqual(result[1]["status"], "failed")
        self.assertEqual(result[1]["result"], [{"type": "text", "text": "no device"}])
        self.assertEqual(result[2]["exit_code"], 1)
        self.assertNotIn("SECRET", json.dumps(result))

    def test_claude_boundary_requires_since_and_uuid(self):
        self.use_claude()
        for override in ({"timestamp": "2020-01-01T00:00:00Z"}, {"uuid": None},
                         {"sessionId": "other"}, {"isSidechain": True}, {"isMeta": True},
                         {"timestamp": "2026-01-01T00:00:00"}):
            self.write([self.claude_row("user", "request", **override), self.claude_row("assistant", "answer")], self.claude)
            self.assertEqual(self.read(), [])
        self.write([self.claude_row("user", "request")], self.claude)
        self.task.pop("since")
        self.assertEqual(self.read(), [])

    def test_safe_paths_empty_input_and_budgets(self):
        rows = [self.meta, self.start, self.row("agent_message", message="answer")]
        self.write(rows)
        self.assertTrue(self.read())
        for path in ("", str(self.root / "arbitrary.jsonl"), str(self.root / "claude/projects/-test/subagents/session.jsonl"),
                     str(self.codex.parent / "rollout-other.jsonl"), "relative.jsonl"):
            event = {**self.event, "transcript_path": path}
            self.assertEqual(transcript.read_turn(event, self.task), [])
        for event, task in (({}, {}), (None, {}), (self.event, None),
                            ({**self.event, "session_id": "../session"}, self.task)):
            self.assertEqual(transcript.read_turn(event, task), [])
        with patch.object(transcript, "MAX_BYTES", 10):
            self.assertEqual(self.read(), [])
        with patch.object(transcript, "MAX_ROWS", 1):
            self.assertEqual(self.read(), [])
        self.codex.write_text("not json", encoding="utf-8")
        self.assertEqual(self.read(), [])

    def test_link_escape_rejected(self):
        target = self.write([self.meta, self.start], self.root / "outside.jsonl")
        self.codex.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.codex.symlink_to(target)
        except OSError:
            self.skipTest("symlink creation unavailable for this Windows token")
        self.assertEqual(self.read(), [])

    def test_default_host_root_and_reject_without_opening(self):
        default = self.root / ".codex/sessions/2026/12/29/rollout-test-session.jsonl"
        self.write([self.meta, self.start, self.row("agent_message", message="answer")], default)
        self.event["transcript_path"] = str(default)
        with patch.dict(os.environ, CODEX_HOME="", CLAUDE_CONFIG_DIR=""), patch.object(Path, "home", return_value=self.root):
            self.assertEqual(self.read(), [{"kind": "assistant", "text": "answer"}])
        self.event["transcript_path"] = str(self.root / "project.jsonl")
        with patch.object(Path, "open", side_effect=AssertionError("unauthorized file opened")):
            self.assertEqual(self.read(), [])


if __name__ == "__main__":
    unittest.main()
