"""Exercise both project hook payloads without network access or a device."""
import io
import json
import os
from unittest.mock import Mock

import pytest

import hook


@pytest.fixture
def events(tmp_path, monkeypatch):
    monkeypatch.setattr(hook, "STATE", tmp_path / "state")
    monkeypatch.setattr(hook, "LOCAL", tmp_path / "bank.local")
    monkeypatch.delenv("EXFW_HINDSIGHT_OFF", raising=False)
    client = Mock(return_value={"results": [], "success": True, "async": True})
    monkeypatch.setattr(hook, "post", client)

    def send(kind, **fields):
        event = dict(session_id="one", cwd=str(hook.ROOT), hook_event_name=kind)
        event.update(fields)
        return hook.handle(event, "exfw-test")

    return send, client


def test_bounded_context(events):
    send, client = events
    client.return_value = {"results": [{"text": x} for x in ["第一条", "第一条", "第二条", "第三条", "第四条"]]}
    def query():
        result = send("UserPromptSubmit", prompt="$generate-case 生成脚本，打开测试应用")
        return result["hookSpecificOutput"]["additionalContext"]
    assert query().splitlines()[1:] == ["第一条", "第二条", "第三条"]
    bank, path, data = client.call_args.args
    assert (bank, path) == ("exfw-test", "/recall")
    assert data["max_tokens"] == 480 and data["budget"] == "low"
    assert data["types"] == ["observation", "experience", "world"] and data["prefer_observations"] is True
    assert data["min_scores"] == {"reranker": 0.7}
    client.return_value = {"results": [{"text": "长" * 2000}]}
    assert send("UserPromptSubmit", prompt="调试搜索用例") is None
    first = "重要经验" * 110
    client.return_value = {"results": [{"text": x} for x in (first, "放不下" * 80, "后续短经验")]}
    context = query()
    assert len(context) <= 640 and context.splitlines()[1:] == [first, "后续短经验"]


def test_query_uses_business_scene_and_retains_the_full_correction(events):
    send, client = events
    prompt = ("请用项目 $generate-case 连接 exfw-device MCP，独立生成和调试一条动态模型用例。"
              "世界时钟城市搜索。从桌面打开时钟，搜索巴黎，验证结果，返回桌面。"
              "请完成预检。仅授权测试手机。纠正：输入框显示城市名不代表结果列表命中。")
    send("UserPromptSubmit", prompt=prompt)
    assert client.call_count == 1
    query = client.call_args.args[2]["query"]
    assert query.startswith("世界时钟城市搜索。") and len(query) <= 180
    assert all(w in query for w in ("搜索巴黎", "验证结果", "输入框"))
    assert not any(w in query for w in ("MCP", "模型", "预检", "授权"))
    send("Stop", last_assistant_message="按文字点新建失败，改用控件描述打开。仅探索，未回放。")
    content = client.call_args.args[2]["items"][0]["content"]
    assert all(w in content for w in ("世界时钟", "输入框显示城市名", "改用控件描述", "未回放"))


@pytest.mark.parametrize(("prompt", "goal"), [
    ("请用动态模型生成一条用例：打开百度，搜索 magic9，验证结果，回到桌面。", "打开百度，搜索 magic9"),
    ("已授权调试，使用 MCP，只跑一轮。用例名称：阅读器添加书签。返回书架。", "阅读器添加书签"),
    ("使用MCP连接手机，生成并调试一条用例。相机模式切换。", "相机模式切换"),
    ("/debug-case 调试登录页误判成功。输出目录在 artifacts/test", "登录页误判成功"),
])
def test_query_removes_execution_instructions(events, prompt, goal):
    send, client = events
    send("UserPromptSubmit", prompt=prompt)
    query = client.call_args.args[2]["query"]
    assert query.startswith(goal) and len(query) <= 180
    assert not any(w in query for w in ("MCP", "授权", "模型", "连接手机", "只跑"))


def test_queries_keep_different_goals_beyond_the_entry(events):
    send, client = events
    queries = []
    for goal in ("切换刷新率", "打开护眼模式"):
        send("UserPromptSubmit", prompt="调试用例。进入设置，打开显示和亮度，" + goal + "。")
        query = client.call_args.args[2]["query"]
        assert "进入设置，打开显示和亮度，" + goal in query
        queries.append(query)
    assert queries[0] != queries[1]
    send("UserPromptSubmit", prompt="请使用MCP打开百度搜索magic9并生成脚本")
    assert "打开百度搜索magic9" in client.call_args.args[2]["query"]
    assert "MCP" not in client.call_args.args[2]["query"]


def test_long_task_keeps_final_goal_and_later_correction(events):
    send, client = events
    send("UserPromptSubmit", prompt="调试用例。进入显示设置。" + "依次核对各组开关状态。" * 120 + "恢复原亮度。")
    query = client.call_args.args[2]["query"]
    assert "显示设置" in query and "恢复原亮度" in query and len(query) <= 1044
    send("UserPromptSubmit", prompt="纠正：先关闭自动亮度再调整。")
    query = client.call_args.args[2]["query"]
    assert "显示设置" in query and "先关闭自动亮度" in query and len(query) <= 1044


def test_long_sentences_keep_middle_evidence_and_still_filter_private_data(events):
    send, client = events
    steps = "核对候选列表并下滑，" * 30
    scene = steps + "切换到综合页，" + steps + "返回桌面"
    private = steps + "账号：模拟用户甲"
    send("UserPromptSubmit", prompt="调试搜索用例。" + scene + "。" + private)
    query = client.call_args.args[2]["query"]
    assert scene in query and "模拟用户甲" not in query
    lesson = steps + "等待页面误判，改用列表独有控件，" + steps + "复验通过"
    send("Stop", last_assistant_message=lesson + "。" + private)
    content = client.call_args.args[2]["items"][0]["content"]
    assert scene in content and lesson in content and "模拟用户甲" not in content


@pytest.mark.parametrize("prompt", [
    "讨论用例编写规范", "请解释测试框架的约定", "介绍用例规范和交付要求",
])
def test_discussion_does_not_start_a_task(events, prompt):
    send, client = events
    send("UserPromptSubmit", prompt=prompt)
    send("Stop", last_assistant_message="必须遵循框架规范，避免失败。")
    assert not client.called


@pytest.mark.parametrize("reply", [
    "", "完成。已生成脚本。回放通过。没有新增经验。", "尚未真机复验。", "全部通过，没有失败。",
])
def test_empty_conclusions_skip_retain_once(events, reply):
    send, client = events
    send("UserPromptSubmit", prompt="调试设置刷新率用例")
    send("Stop", last_assistant_message=reply)
    send("Stop", last_assistant_message="重复事件中的操作失败")
    assert client.call_count == 1
    assert '"status": "skipped"' in (hook.STATE / "receipts.jsonl").read_text(encoding="utf-8")


def test_correction_is_retained_even_without_an_assistant_lesson(events):
    send, client = events
    send("UserPromptSubmit", prompt="调试用例。用户纠正：输入框有城市名不代表搜索结果命中。")
    send("Stop", last_assistant_message="收到。尚未真机复验。")
    assert client.call_count == 2
    item = client.call_args.args[2]["items"][0]
    assert "不代表搜索结果命中" in item["content"] and "未关联" in item["context"]
    send("UserPromptSubmit", prompt="继续")
    send("Stop", last_assistant_message="完成。")
    assert client.call_count == 2  # No repeated query or resubmission on a plain continuation.


@pytest.mark.parametrize("position", ["first", "last"])
def test_lesson_extraction_is_independent_of_artifact_order(events, position):
    send, client = events
    send("UserPromptSubmit", prompt="生成并调试搜索用例")
    lesson = "按文字定位失败，改用控件描述打开入口。"
    filler = "已生成脚本。" * 100 + "[产物](outputs/private/test_case.py)\n"
    reply = lesson + filler if position == "first" else filler + lesson
    send("Stop", last_assistant_message=reply)
    content = client.call_args.args[2]["items"][0]["content"]
    assert lesson.rstrip("。") in content and "已生成脚本" not in content and "private" not in content


@pytest.mark.parametrize("proof", ["轮次1；通过0，失败1，错误0；标准异常AssertionError", "轮次1；通过1，失败0，错误0", ""])
def test_meaningful_conclusions_do_not_depend_on_outcome(events, monkeypatch, proof):
    send, client = events
    monkeypatch.setattr(hook.evidence, "summary", Mock(return_value=proof))
    send("UserPromptSubmit", prompt="调试搜索用例")
    send("Stop", last_assistant_message="同名城市容易误判，城市名与国家共同核对。回车后等列表稳定。[结果](outputs/private/session_result.json)")
    assert client.call_count == 2
    content = client.call_args.args[2]["items"][0]["content"]
    assert "城市名与国家共同核对" in content and "回车后等列表稳定" in content
    assert (proof or "未关联") in content
    send("UserPromptSubmit", prompt="调试搜索用例")
    send("Stop", last_assistant_message="[结果](outputs/private/session_result.json)")
    assert client.call_count == 3


def test_recall_keeps_native_rank_without_type_quotas(events):
    send, client = events
    client.return_value = {"results": [
        {"type": "world", "text": "用户纠正要核对回执，尚未复验"},
        {"type": "observation", "text": "入口误判"},
        {"type": "experience", "text": "改用详情"},
        {"type": "world", "text": "另一次调试"},
    ]}
    result = send("UserPromptSubmit", prompt="调试归柜用例")
    lines = result["hookSpecificOutput"]["additionalContext"].splitlines()
    assert lines[1:] == ["用户纠正要核对回执，尚未复验", "入口误判", "改用详情"]
    client.return_value["results"][1]["text"] = "长" * 2000
    result = send("UserPromptSubmit", prompt="调试归柜用例")
    context = result["hookSpecificOutput"]["additionalContext"]
    assert len(context) <= 640 and "尚未复验" in context
    client.return_value["results"] = client.return_value["results"][:1]
    result = send("UserPromptSubmit", prompt="继续调试脚本")
    assert "归柜" in client.call_args.args[2]["query"]
    assert "尚未复验" in result["hookSpecificOutput"]["additionalContext"]


def test_timeout_budget_is_below_host_limit(monkeypatch):
    http = Mock()
    http.open.side_effect = TimeoutError()
    monkeypatch.setattr(hook.urllib.request, "build_opener", lambda *_: http)
    for path, timeout in (("/recall", 3.5), ("", 2)):
        with pytest.raises(TimeoutError):
            hook.post("exfw-test", path, {})
        assert http.open.call_args.kwargs["timeout"] == timeout


def test_claude_no_turn_id_unverified_correction_and_followup(events):
    send, client = events
    assert send("UserPromptSubmit", prompt="/debug-case 归柜页误判成功。实际只是暂存。") is None
    send("Stop", last_assistant_message="尚未真机复验。")
    _, path, body = client.call_args.args
    item = body["items"][0]
    assert path == "" and body["async"] and body["operation_id"] in item["document_id"]
    assert "只是暂存" in item["content"] and "尚未真机复验" in item["content"]
    assert "未关联" in item["context"]
    send("Stop", last_assistant_message="重复的结束事件")
    assert client.call_count == 2
    send("UserPromptSubmit", prompt="继续")
    assert client.call_count == 2
    send("Stop", last_assistant_message="回执超时，改为等待收件编号。")
    assert "归柜页" in client.call_args.args[2]["items"][0]["content"]
    assert "归柜页" not in (hook.STATE / "receipts.jsonl").read_text(encoding="utf-8")


@pytest.mark.parametrize("config", [".codex/hooks.json", ".claude/settings.json"])
def test_project_hooks_only_at_turn_boundaries(config):
    hooks = json.loads((hook.ROOT / config).read_text(encoding="utf-8"))["hooks"]
    assert set(hooks) == {"UserPromptSubmit", "Stop"}


def test_codex_stop_uses_only_current_turn_reply(events, monkeypatch):
    send, client = events
    monkeypatch.setattr(hook.time, "time", lambda: 1000)
    summary = Mock(return_value="失败1，错误0，标准异常AssertionError")
    monkeypatch.setattr(hook.evidence, "summary", summary)
    send("UserPromptSubmit", turn_id="t1", prompt="调试归柜用例")
    send("Stop", turn_id="t1", session_id="two", last_assistant_message="通过")
    send("Stop", turn_id="t2", last_assistant_message="通过")
    assert client.call_count == 1 and not summary.called
    reply = "复验失败。[结果](outputs/private/session_result.json)"
    send("Stop", turn_id="t1", last_assistant_message=reply)
    summary.assert_called_once_with(reply, hook.ROOT, 1000)
    item = client.call_args.args[2]["items"][0]
    assert "失败1" in item["context"] and "private" not in str(item)


def test_stable_operation_on_replayed_turn(events):
    send, client = events
    ids = []
    for _ in range(2):
        send("UserPromptSubmit", turn_id="repeat", prompt="验证脚本的判据")
        send("Stop", turn_id="repeat", last_assistant_message="回放受阻")
        ids.append(client.call_args.args[2]["operation_id"])
    assert ids[0] == ids[1]


@pytest.mark.parametrize("prompt", [
    "写一首小诗", "用例不要记忆", "禁止外发这次调试结论", "用例测试。sk-example-fake",
    "调试脚本。密码：模拟短值", "调试 /data/sensitive", "do not retain this debug-case",
])
def test_skip_cancels_previous_turn(events, prompt):
    send, client = events
    send("UserPromptSubmit", prompt="生成一个用例")
    client.reset_mock()
    send("UserPromptSubmit", prompt=prompt)
    send("Stop", last_assistant_message="不得记录")
    assert not client.called


def test_redact_both_directions(events):
    send, client = events
    send("UserPromptSubmit", prompt="调试归柜。设备号 redacted。见 https://redacted。\n```python\nredacted\n```")
    send("Stop", last_assistant_message="操作失败。私钥 redacted。\nself.redacted()\nuser@redacted")
    calls = str(client.call_args_list)
    assert "归柜" in calls and "操作失败" in calls and "redacted" not in calls


def test_expiration_and_root(events, tmp_path):
    send, client = events
    send("UserPromptSubmit", cwd=str(hook.ROOT.parent), prompt="调试脚本")
    assert not client.called
    send("UserPromptSubmit", prompt="生成测试脚本")
    old = next(hook.STATE.glob("*.json"))
    os.utime(old, (1, 1))
    send("UserPromptSubmit", session_id="other", prompt="调试用例")
    assert not old.exists()


def test_cli_off_disabled_and_unavailable(events, monkeypatch, capsys):
    _, client = events

    def run(data):
        monkeypatch.setattr(hook.sys, "stdin", io.StringIO(data))
        hook.main()

    payload = json.dumps(dict(session_id="a", cwd=str(hook.ROOT), hook_event_name="UserPromptSubmit",
                              prompt="调试脚本"))
    run(payload)
    hook.LOCAL.write_text("../wrong", encoding="utf-8")
    run(payload)
    hook.LOCAL.write_text("exfw-test", encoding="utf-8")
    run("null")
    run("{malformed")
    monkeypatch.setenv("EXFW_HINDSIGHT_OFF", "1")
    run(payload)
    monkeypatch.delenv("EXFW_HINDSIGHT_OFF")
    assert not client.called
    client.side_effect = TimeoutError("sensitive")
    run(payload)
    run(json.dumps(dict(session_id="a", cwd=str(hook.ROOT), hook_event_name="Stop",
                        last_assistant_message="回放受阻")))
    assert client.call_count == 2
    receipts = (hook.STATE / "receipts.jsonl").read_text(encoding="utf-8")
    assert receipts.count("TimeoutError") == 2 and "sensitive" not in receipts
    assert capsys.readouterr() == ("", "")
