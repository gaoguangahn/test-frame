"""Capture current-turn lessons without a host transcript, network, or device."""
import json
from unittest.mock import Mock

import pytest

import hook


@pytest.fixture
def capture(tmp_path, monkeypatch):
    monkeypatch.setattr(hook, "STATE", tmp_path / "state")
    client = Mock(return_value={"results": [], "success": True, "async": True})
    monkeypatch.setattr(hook, "post", client)
    reader = Mock(return_value=[])
    monkeypatch.setattr(hook.transcript, "read_turn", reader)

    def send(kind, **fields):
        event = dict(session_id="capture", turn_id="turn-one", cwd=str(hook.ROOT),
                     hook_event_name=kind)
        event.update(fields)
        return hook.handle(event, "exfw-test")

    send("UserPromptSubmit", prompt="调试世界时钟城市搜索用例")
    return send, client, reader


def retained(client):
    writes = [call.args[2] for call in client.call_args_list if call.args[1] == ""]
    assert len(writes) == 1
    return writes[0]["items"][0]


def click(args, result=None, status="success"):
    return dict(kind="mcp", name="click", args=args, result=result or {}, status=status)


def miss():
    return dict(kind="mcp", name="find_elements", args={"text": "新建"}, result={"total": 0}, status="success")


def test_missed_lookup_keeps_next_attempt_without_routine_steps(capture):
    send, client, reader = capture
    reader.return_value = [
        click({"element_id": "e1"}, {"element": {"text": "首页"}}),
        miss(),
        click({"element_id": "temporary-element"},
              {"element": {"resourceId": "clock:id/add", "description": "新建"}}),
        click({"element_id": "e3"}, {"element": {"text": "巴黎"}}),
    ]
    send("Stop", last_assistant_message="通过")
    content = retained(client)["content"]
    assert all(word in content for word in ("text=新建", "命中0个", "clock:id/add", "description=新建"))
    assert not any(word in content for word in ("temporary-element", "首页", "巴黎"))
    reader.assert_called_once()


def test_capture_excludes_screen_input_credentials_and_unrelated_tools(capture):
    send, client, reader = capture
    reader.return_value = [
        miss(),
        click({"element_id": "e1", "observation_id": "observation-private"}, {
            "element": {"resourceId": "clock:id/add"},
            "after": {"text": "screen-private", "screenshot": "image-private"},
            "hierarchy": "hierarchy-private", "serial": "device-private",
        }),
        dict(kind="mcp", name="input_text", args={"text": "input-private"},
             result={"text": "input-result-private"}, status="success"),
        dict(kind="mcp", name="get_page", args={},
             result={"text": "page-private", "nodes": ["tree-private"]}, status="success"),
        dict(kind="mcp", name="send_email", args={"to": "mail-private"},
             result="unrelated-private", status="success"),
        dict(kind="assistant", text="密码：credential-private。sk-synthetic-private"),
        dict(kind="user", text="账号：person-private@example.test"),
    ]
    send("Stop", last_assistant_message="通过")
    payload = json.dumps(retained(client), ensure_ascii=False)
    assert "clock:id/add" in payload
    assert not any(value in payload for value in (
        "observation-private", "screen-private", "image-private", "hierarchy-private",
        "device-private", "input-private", "input-result-private", "page-private", "tree-private",
        "mail-private", "unrelated-private", "credential-private", "sk-synthetic-private",
        "person-private", "send_email",
    ))


def test_pytest_output_can_link_debug_directory_to_execution_evidence(capture, monkeypatch):
    send, client, reader = capture
    proof = "轮次1；通过1，失败0，错误0"
    summary = Mock(return_value=proof)
    monkeypatch.setattr(hook.evidence, "summary", summary)
    reader.return_value = [dict(
        kind="command", command="uv run python -m pytest tests/test_clock.py -p exfw.debug.plugin",
        output="调试输出目录：artifacts/capture-run/authorized\n1 passed\nraw-log-private",
        exit_code=0,
    )]
    send("Stop", last_assistant_message="搜索框容易误判，改为核对候选项。")
    item = retained(client)
    assert summary.called
    assert any("调试输出目录：artifacts/capture-run/authorized" in call.args[0]
               for call in summary.call_args_list)
    assert all(call.args[1] == hook.ROOT for call in summary.call_args_list)
    assert proof in item["content"] and proof in item["context"]
    assert "raw-log-private" not in json.dumps(item)


def test_locator_edit_keeps_change_without_sending_source_code(capture):
    send, client, reader = capture
    reader.return_value = [dict(kind="edit", patch="""*** Begin Patch
*** Update File: tests/test_clock.py
@@
-        self.device.click(description="新建")
+        self.device.click(resourceId="clock:id/add")
+        unrelated_source_marker = "code-private"
*** End Patch""")]
    send("Stop", last_assistant_message="通过")
    content = retained(client)["content"]
    assert all(word in content for word in ("description", "新建", "resourceId", "clock:id/add"))
    assert not any(word in content for word in (
        "self.device", "unrelated_source_marker", "code-private", "*** Begin Patch", "tests/test_clock.py",
    ))


def test_routine_generation_does_not_submit_a_document(capture):
    send, client, reader = capture
    reader.return_value = [
        dict(kind="mcp", name="find_elements", args={"text": "新建"}, result={"total": 1}, status="success"),
        click({"element_id": "e1"}, {"element": {"description": "新建"}}),
        dict(kind="edit", patch='+ self.device.click(description="新建")'),
        miss(),  # 单次查空不是一次修复。
        dict(kind="command", command="python -m pytest test_clock.py", output="1 passed", exit_code=0),
    ]
    send("Stop", last_assistant_message="打开世界时钟，搜索巴黎，确认候选。脚本已生成，回放通过。")
    assert client.call_count == 1 and client.call_args.args[1] == "/recall"


def test_repeated_stop_does_not_resubmit_captured_turn(capture):
    send, client, reader = capture
    reader.return_value = [miss(), click({"element_id": "e2"}, {"element": {"description": "新建"}})]
    send("Stop", last_assistant_message="通过")
    first = retained(client)
    send("Stop", last_assistant_message="通过")
    assert retained(client) == first
    assert client.call_count == 2  # One recall and one retain.
    reader.assert_called_once()


@pytest.mark.parametrize(("reply", "writes"), [
    ("按文字定位失败，改用控件描述打开入口。仅探索，未回放。", 1),
    ("经验，输入页和结果页共用 Activity，需要等结果列表出现。", 1),
    ("通过", 0),
])
def test_missing_transcript_preserves_final_answer_fallback(capture, reply, writes):
    send, client, reader = capture
    reader.return_value = []
    send("Stop", last_assistant_message=reply)
    assert client.call_count == 1 + writes
    if writes:
        content = retained(client)["content"]
        assert reply.rstrip("。") in content and "未关联" in content
    else:
        assert '"status": "skipped"' in (hook.STATE / "receipts.jsonl").read_text(encoding="utf-8")


def test_password_result_never_contributes_a_locator(capture):
    send, client, reader = capture
    reader.return_value = [
        dict(kind="mcp", name="find_elements", args={"text": "2468"},
             result={"total": 1, "elements": [{"password": True}]}, status="success"),
        click({"text": "1357"}, {"element": {"password": True}}),
    ]
    send("Stop", last_assistant_message="登录页误判，改为等待首页。")
    content = retained(client)["content"]
    assert "2468" not in content and "1357" not in content


def test_only_execution_error_and_replacement_are_projected(capture):
    send, client, reader = capture
    reader.return_value = [
        dict(kind="command", command="python -m pytest test_clock.py", exit_code=1,
             output='> self.device.click(text="新建")\nE  ElementNotFoundError: private'),
        dict(kind="command", command='Set-Content test_clock.py self.device.click(text="other")',
             output="", exit_code=0),
        dict(kind="edit", patch='- self.device.click(text="新建")\n+ self.device.click(description="新建")'),
    ]
    send("Stop", last_assistant_message="通过")
    content = retained(client)["content"]
    assert "ElementNotFoundError" in content and "description=新建" in content
    assert all(word not in content for word in ("private", "other", "test_clock.py", "self.device"))


def test_repeated_errors_are_bounded(capture):
    send, client, reader = capture
    reader.return_value = [dict(kind="assistant", text=f"等待候选超时第{i}次") for i in range(1000)]
    send("Stop", last_assistant_message="改为核对搜索结果列表。")
    content = retained(client)["content"]
    assert "第0次" in content and "第999次" in content and 8000 < len(content) < 8600
