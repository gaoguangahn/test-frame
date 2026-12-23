"""以模拟宿主记录和回环接口测试 Stop，无需手机、外网或真实密钥。"""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from threading import Thread

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVENT = dict(type="定位", context="菜单", problem="误点", evidence="进入其他页面",
             resolution="", status="observed")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    shutil.copytree(ROOT / "ai/memory", tmp_path / "ai/memory")
    local = tmp_path / ".ai-memory"
    local.mkdir()
    calls = []
    replies = [[EVENT]]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/v1/chat/completions"
            assert self.headers["Authorization"] == "Bearer local%test"
            calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            content = json.dumps({"events": replies[-1]})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    ini = local / "memory.ini"
    ini.write_text(f"[memory]\nenabled=true\nbase_url=http://127.0.0.1:{server.server_port}/v1\n"
                   "api_key=local%test\nmodel=mock\n", encoding="utf8")

    def stop(host, rows, turn="t1"):
        config = ".codex/hooks.json" if host == "codex" else ".claude/settings.json"
        action = json.loads((ROOT / config).read_text(encoding="utf8"))["hooks"]["Stop"][0]["hooks"][0]
        assert action["async"] and action["command"].endswith("extract.py " + host)
        path = tmp_path / "会话.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")
        data = dict(cwd=str(tmp_path), session_id="one", hook_event_name="Stop",
                    transcript_path=str(path), turn_id=turn)
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", "ai/memory/extract.py", host],
                                cwd=tmp_path, input=json.dumps(data), capture_output=True,
                                text=True, check=True, timeout=10)
        return json.loads(result.stdout)

    try:
        yield stop, local, calls, replies
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def codex(kind, **kwargs):
    return dict(type="event_msg" if kind in ("task_started", "user_message", "agent_message") else "response_item",
                payload=dict(type=kind, **kwargs))


def test_codex_scope_and_dedup(workspace):
    stop, local, calls, replies = workspace
    rows = [codex("task_started", turn_id="t0"), codex("user_message", message="旧对话"),
            codex("task_started", turn_id="t1"), codex("user_message", message="生成用例 api_key=private"),
            codex("message", role="user", content=[dict(text="<skill>\n<name>generate-case</name>")]),
            codex("function_call", name="mcp__exfw-device__observe", arguments="{}", call_id="a"),
            codex("function_call_output", call_id="a", output='{"nodes":"' + 'a'*70000 + '"}')]
    assert not stop("codex", rows)
    record = next((local / "pending").glob("*.json"))
    assert json.loads(record.read_text(encoding="utf8"))["events"] == [EVENT]
    record.unlink()
    stop("codex", rows)
    rows += [codex("task_started", turn_id="t2"), codex("user_message", message="讨论 debug-case")]
    stop("codex", rows, "t2")
    assert len(calls) == 1
    prompt = calls[0]["messages"][0]["content"]
    assert "generate-case" in prompt and "debug-case" not in prompt
    text = calls[0]["messages"][1]["content"]
    assert "生成用例" in text and all(x not in text for x in ["旧对话", "private", "nodes"])
    rows.append(codex("agent_message", message="说明" * 1800 + "长回复结论"))
    replies.append([])
    rows.append(codex("function_call", name="exec_command", arguments=json.dumps(
        {"cmd": "cat ai/skills/debug-case/SKILL.md # exfw:debug-case"})))
    stop("codex", rows, "t2")
    assert "长回复结论" in calls[-1]["messages"][-1]["content"]
    assert len(calls) == 2 and not list((local / "pending").glob("*"))


def test_claude_skill_failure_retry_and_disabled(workspace):
    stop, local, calls, replies = workspace
    rows = [dict(type="user", uuid="1", message=dict(content="帮我调试")),
            dict(type="assistant", message=dict(content=[
                dict(type="tool_use", name="Skill", input={"skill": "debug-case"})]))]
    replies.append([{"context": "缺少证据"}])
    assert "systemMessage" in stop("claude", rows)
    prompt = calls[0]["messages"][0]["content"]
    assert "debug-case" in prompt and "generate-case" not in prompt
    assert list((local / "state").glob("*.failed"))
    replies.pop()
    assert not stop("claude", rows)
    assert not list((local / "state").glob("*.failed"))
    rows.append(dict(type="user", uuid="2", message=dict(content="<command-name>/dreaming</command-name>")))
    stop("claude", rows)
    assert len(calls) == 2
    rows.append(dict(type="user", uuid="3", message=dict(content="<command-name>/generate-case</command-name>")))
    stop("claude", rows)
    assert len(calls) == 3
    rows.append(dict(type="user", uuid="4", message=dict(content="讲讲 <command-name>/debug-case</command-name>")))
    stop("claude", rows)
    assert len(calls) == 3
    rows.pop()
    (local / "memory.ini").unlink()
    rows[-1]["uuid"] = "4"
    stop("claude", rows)
    assert len(calls) == 3


def test_joint_task_shares_one_request(workspace):
    stop, _, calls, _ = workspace
    rows = [dict(type="user", uuid="1", message=dict(content="<command-name>/generate-case</command-name>")),
            dict(type="assistant", message=dict(content=[
                dict(type="tool_use", name="Skill", input={"skill": "debug-case"})]))]
    assert not stop("claude", rows)
    assert len(calls) == 1
    prompt = calls[0]["messages"][0]["content"]
    assert prompt.count("# 任务与背景") == 1
    assert prompt.index("generate-case") < prompt.index("debug-case")


def test_replay_history(workspace, monkeypatch):
    _, local, calls, _ = workspace
    root = local.parent
    monkeypatch.setenv("CODEX_HOME", str(root / "codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(root / "claude"))

    def cli(*args, ok=True):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", "ai/memory/replay.py", *args],
                                cwd=root, capture_output=True, encoding="utf8", timeout=10)
        assert (result.returncode == 0) == ok, result.stderr
        return result.stdout + result.stderr

    def put(name, rows):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")
        return path

    rows = [dict(type="session_meta", payload=dict(id="s", cwd=str(root)))]
    for day, skill in [(1, "debug-case"), (3, "generate-case")]:
        rows.extend([dict(codex("task_started", turn_id=str(day)), timestamp=f"2026-01-0{day}"),
                     codex("user_message", message=f"任务{day} api_key=private"),
                     codex("message", role="user", content=[dict(text=f"<skill><name>{skill}</name>")])])
    path = put("codex/sessions/2026/test.jsonl", rows)
    put("codex/sessions/other.jsonl",
        [dict(type="session_meta", payload=dict(id="x", cwd=str(root.parent))), *rows[1:]])
    put("claude/projects/project/one.jsonl", [
        dict(type="user", cwd=str(root), sessionId="c", uuid="1", timestamp="2026-01-02",
             message=dict(content="<command-name>/debug-case</command-name> 调试任务")),
        dict(type="user", cwd=str(root), sessionId="c", uuid="2", timestamp="2026-01-04",
             message=dict(content="历史无标记"))])

    listing = cli("list")
    assert len(listing.splitlines()) == 3 and "private" not in listing
    assert "调试任务" in cli("list", "--limit", "2")
    preview = cli("run", "1", "--preview")
    assert "任务3" in preview and "任务1" not in preview and "private" not in preview
    assert not calls
    cli("run", "1")
    assert calls[-1]["messages"][1]["content"] in preview
    cli("run", "2")
    assert "调试任务" in calls[-1]["messages"][1]["content"]
    path.write_text(path.read_text(encoding="utf8").replace("private", "private changed"), encoding="utf8")
    cli("run", "1", ok=False)
    assert "历史无标记" in cli("list", "--all")
    cli("run", "1", ok=False)
    (local / "memory.ini").unlink()
    assert "历史无标记" in cli("run", "1", "--skill", "generate-case", "--preview")
    assert len(calls) == 2 and not (local / "state").exists() and not (local / "pending").exists()
