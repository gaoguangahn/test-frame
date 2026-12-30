"""真实结果文件和线程池，模拟解析器和报告服务的网络边界。"""
from dataclasses import asdict
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from exfw.models.dynamic.analyse import service
from exfw.models.dynamic.analyse.profile import AnalysisProfile
from exfw.models.dynamic.dynamic_pytest import plugin
from exfw.models.dynamic.result import DynamicResultProcessor, parsed_store
from exfw.models.dynamic.result.models import CapturedLog, empty_capture
from exfw.models.dynamic.result.reader import load_session_result
from exfw.models.dynamic.upload.service import ReportClient
from exfw.pytest_framework.core.runtime import RunConfig
from exfw.pytest_framework.hooks import session_results
from exfw.pytest_framework.result.models import CaseResult
from exfw.pytest_framework.result.store import SESSION_RESULT_KEY, SessionResultStore


def _context(name="open"):
    return {"round": 1, "case": name, "case_id": name, "nodeid": f"test.py::{name}"}


def test_parsed_updates_preserve_order_and_previous_snapshot_on_failure(tmp_path, monkeypatch):
    store = parsed_store.ParsedResultStore(tmp_path, "run")
    rows = [{"success": True, "metrics": [1, 2]}]
    store.update(_context(), rows, [])
    store.update(_context("back"), [], rows)
    rows[0]["metrics"].append(3)
    store.update(_context(), [], [{"scene": "启动"}])
    store.update({"round": 1, "case": "__round_logs__"}, rows, [])
    snapshot = store.data
    cases = snapshot.rounds[0].cases
    assert [c.case_name for c in cases] == ["back", "open"]
    assert cases[0].trace_results[0]["metrics"] == [1, 2]
    assert snapshot.rounds[0].round_logs == rows
    assert json.loads(store.path.read_text(encoding="utf-8")) == asdict(snapshot)

    before = store.path.read_bytes()
    monkeypatch.setattr(parsed_store, "atomic_write_json", Mock(side_effect=OSError("write failed")))
    for context in (_context(), {"round": 1, "case": "__round_logs__"}, {**_context(), "round": 2}):
        with pytest.raises(OSError, match="write failed"):
            store.update(context, [], [])
        assert store.data is snapshot
        assert store.path.read_bytes() == before


@pytest.fixture
def session(tmp_path, monkeypatch):
    store = SessionResultStore(RunConfig(tmp_path / "project.yaml", "lab", (), tmp_path, artifact_layout="round"))
    store.update_extension("dynamic_model", {"local_run_id": "run"})
    (tmp_path / "main_device_info.json").write_text(
        json.dumps({"serial": "offline", "model": "test", "detail": {}}), encoding="utf-8",
    )
    client_put = Mock(return_value={"id": "device", "report_id": "report"})
    monkeypatch.setattr(ReportClient, "put", client_put)
    parser = Mock()
    parser.parse.return_value = ([], [{"success": True, "scene": "启动"}])
    monkeypatch.setattr(service, "AnalysisService", lambda _, *, profile: parser)
    return store, client_put


def _sent_cases(client_put):
    return [body for (path, body), _ in client_put.call_args_list if "/cases/" in path]


@pytest.mark.parametrize("order", ["analysis_first", "teardown_first", "submit_failed"])
def test_upload_only_after_final_case_and_analysis(tmp_path, session, order, monkeypatch):
    store, client_put = session
    reporter = DynamicResultProcessor(
        tmp_path, store, analysis_profile=AnalysisProfile(trace={}, log={}), upload_url="http://offline", local_run_id="run",
    )
    reporter.start_upload("task")
    capture = empty_capture()
    capture["traces"].append({"name": "launch.pftrace", "path": "round_001/open/traces/launch.pftrace",
                              "description": "启动"})
    reporter.save_capture(_context(), capture)
    round_capture = empty_capture()
    round_capture["logs"].append({"name": "jank_log", "stage": "stop", "path": "round_001/logs/JankRaw.log"})
    round_capture["errors"].append({"name": "dmesg_log", "stage": "start", "error": "offline"})

    def finish_case():
        store.set_case(1, CaseResult("open", "test.py::open", "open", outcome="passed"))
        reporter.case_finished(1, "open")

    try:
        round_result = reporter.submit_case_result(
            {"round": 1, "case": "__round_logs__"}, round_capture,
        )
        assert round_result is not None
        round_result.result(timeout=5)
        if order == "teardown_first":
            finish_case()
            assert not _sent_cases(client_put)
        if order == "submit_failed":
            monkeypatch.setattr(reporter._executor, "submit", Mock(side_effect=RuntimeError("pool stopped")))
        future = reporter.process_artifacts(_context(), capture)
        if future is not None:
            future.result(timeout=5)
        if order != "teardown_first":
            assert not _sent_cases(client_put)
            finish_case()
        reporter.case_finished(1, "open")
    finally:
        reporter.shutdown()

    [body] = _sent_cases(client_put)
    assert body["capture_status"] == "completed" and body["status"] == "passed"
    assert body["analysis_status"] == ("failed" if order == "submit_failed" else "completed")
    ext = store.data.rounds[0].cases[0].extensions["dynamic_model"]
    assert ext["capture"] == capture and "traces" not in ext
    assert store.data.round_extensions[1]["dynamic_model"]["capture"] == round_capture
    assert body["traces"] == [{"name": "launch.pftrace", "scene": "启动", "available": True}]
    [round_body] = [data for (path, data), _ in client_put.call_args_list if path.endswith("/logs")]
    assert round_body["capture_status"] == "partial"
    assert round_body["logs"] == [{"name": "JankRaw.log", "stage": "stop", "type": "jank_log", "available": True}]
    assert reporter.summary()["capture_errors"] == 1
    assert "capture" not in reporter.summary()
    reporter._analysis.parse.assert_any_call(
        [CapturedLog(tmp_path / "round_001/logs/JankRaw.log", "jank_log", "stop")],
        [], "Honor", trace_scenes={},
    )
    if order != "submit_failed":
        reporter._analysis.parse.assert_any_call(
            [], [tmp_path / "round_001/open/traces/launch.pftrace"], "Honor", trace_scenes={"launch.pftrace": "启动"},
        )
    if order == "submit_failed":
        assert ext["analysis"]["error"] == "pool stopped"
    store.finish(0)
    result = reporter.upload_session("task")
    assert result is not None
    assert result["status"] == ("partial" if order == "submit_failed" else "completed")
    assert len(_sent_cases(client_put)) == 1
    assert reporter.summary()["upload"] == {"completed": 2}


def test_failed_incremental_upload_retries_only_missing_case(tmp_path, session):
    store, client_put = session
    reporter = DynamicResultProcessor(tmp_path, store, analysis_profile=None, upload_url="http://offline", finish_task=True)

    def put(path, body):
        if "/cases/" in path and len(_sent_cases(client_put)) == 1:
            raise ConnectionError("offline")
        return {"id": "device", "report_id": "report"}

    client_put.side_effect = put
    store.set_case(1, CaseResult("open", "test.py::open", "open", outcome="failed", failure={"phase": "setup"}))
    reporter.case_finished(1, "open")  # setup 失败，采集 fixture 未执行。
    reporter.submit_case_result({"round": 1, "case": "__round_logs__"}, empty_capture())
    reporter.start_upload("task")
    reporter.shutdown()
    assert reporter.summary()["upload"] == {"completed": 1, "pending": 1}
    store.finish(1)
    result = reporter.upload_session("task")
    assert result is not None
    assert result["report_id"] == "report"
    first, second = _sent_cases(client_put)
    assert first == second and first["capture_status"] == "not_run"
    assert sum(path.endswith("/logs") for (path, _), _ in client_put.call_args_list) == 1
    assert reporter.summary()["upload"] == {"completed": 2}
    assert not (tmp_path / "parsed_results.json").exists()


@pytest.mark.parametrize("failure", ["register", "send"])
def test_persistent_upload_failure_keeps_execution_capture_and_analysis(tmp_path, session, failure):
    store, client_put = session
    reporter = DynamicResultProcessor(
        tmp_path, store, analysis_profile=AnalysisProfile(trace={}, log={}), upload_url="http://offline", local_run_id="run",
    )

    def put(path, body):
        if failure == "register" or "/cases/" in path:
            raise ConnectionError("report unavailable")
        return {"id": "device"}

    client_put.side_effect = put
    reporter.start_upload("task")
    try:
        reporter.submit_case_result(_context(), empty_capture())
        store.set_case(1, CaseResult("open", "test.py::open", "open", outcome="passed"))
        reporter.case_finished(1, "open")
    finally:
        reporter.shutdown()
    store.finish(0)
    result = reporter.upload_session("task")
    assert result is not None
    assert result["status"] == "failed"
    attempts = client_put.call_count if failure == "register" else len(_sent_cases(client_put))
    assert attempts == 2
    [case] = json.loads(store.path.read_text(encoding="utf-8"))["rounds"][0]["cases"]
    assert case["outcome"] == "passed"
    ext = case["extensions"]["dynamic_model"]
    assert ext["capture"] == empty_capture() and ext["analysis"]["status"] == "completed"
    assert ext["upload"] == {"status": "failed", "error": "report unavailable"}
    parsed = json.loads((tmp_path / "parsed_results.json").read_text(encoding="utf-8"))
    assert parsed["rounds"][0]["cases"][0]["trace_results"][0]["scene"] == "启动"


def test_setup_failure_without_upload_is_not_a_missing_case(tmp_path, session):
    store, client_put = session
    reporter = DynamicResultProcessor(tmp_path, store, analysis_profile=None)
    store.set_case(1, CaseResult("open", "test.py::open", "open", outcome="failed"))
    reporter.case_finished(1, "open")
    reporter.shutdown()
    store.finish(1)

    assert reporter.summary() == {
        "total": 1, "capture_errors": 0, "analysis": {"disabled": 1}, "upload": {"disabled": 1},
    }
    [case] = load_session_result(tmp_path)["rounds"][0]["cases"]
    assert case["outcome"] == "failed"
    assert case["extensions"]["dynamic_model"]["capture"] == empty_capture()
    assert not (tmp_path / "parsed_results.json").exists()
    client_put.assert_not_called()


def test_analysis_is_committed_with_next_session_save(tmp_path, session):
    store, _ = session
    reporter = DynamicResultProcessor(
        tmp_path, store, analysis_profile=AnalysisProfile(trace={}, log={}), local_run_id="run",
    )
    try:
        capture = empty_capture()
        reporter.save_capture(_context(), capture)
        store.set_case(1, CaseResult("open", "test.py::open", "open", outcome="passed"))
        before = store.path.read_bytes()
        future = reporter.process_artifacts(_context(), capture)
        assert future is not None
        future.result(timeout=5)
    finally:
        reporter.shutdown()

    def analysis(data):
        return data["rounds"][0]["cases"][0]["extensions"]["dynamic_model"]["analysis"]

    parsed = json.loads((tmp_path / "parsed_results.json").read_bytes())
    assert parsed["rounds"][0]["cases"][0]["trace_results"][0]["success"]
    assert reporter.summary()["analysis"] == {"completed": 1}
    assert analysis(load_session_result(tmp_path)) == {"status": "pending"}
    assert store.path.read_bytes() == before
    store.finish(0)
    assert analysis(load_session_result(tmp_path)) == {"status": "completed", "failed": 0}


def test_failed_session_save_skips_completion_and_closes_client(tmp_path, session, monkeypatch):
    store, client_put = session
    store.initialize()
    before = store.path.read_bytes()
    close = Mock()
    monkeypatch.setattr(ReportClient, "close", close)
    reporter = DynamicResultProcessor(tmp_path, store, analysis_profile=None, upload_url="http://offline")
    stash = pytest.Stash()
    stash[SESSION_RESULT_KEY] = store
    stash[plugin.DYNAMIC_MODEL_RUNTIME_KEY] = Mock(task_id="task", case_result_reporter=reporter)
    config = Mock(spec=pytest.Config, stash=stash)
    manager = pytest.PytestPluginManager()
    for module in (plugin, session_results):
        manager.register(SimpleNamespace(pytest_sessionfinish=module.pytest_sessionfinish))

    write = Mock(side_effect=OSError("disk full"))
    monkeypatch.setattr("exfw.pytest_framework.result.store.atomic_write_json", write)
    reporter.start_upload("task")
    try:
        with pytest.raises(OSError, match="disk full"):
            manager.hook.pytest_sessionfinish(session=SimpleNamespace(config=config), exitstatus=0)
    finally:
        plugin.pytest_unconfigure(config)

    assert store.path.read_bytes() == before
    write.assert_called_once()
    assert client_put.called
    assert not any(path.endswith("/completion") for (path, _), _ in client_put.call_args_list)
    close.assert_called_once()


@pytest.mark.parametrize("failure", ["parse", "save", "transient"])
def test_analysis_errors_and_write_retries_are_distinct(tmp_path, session, monkeypatch, failure):
    store, _ = session
    reporter = DynamicResultProcessor(
        tmp_path, store, analysis_profile=AnalysisProfile(trace={}, log={}), local_run_id="run",
    )
    parser = Mock(return_value=([{"success": True}], []))
    if failure == "parse":
        parser.side_effect = OSError("parse error")
    monkeypatch.setattr(reporter._analysis, "parse", parser)
    write = parsed_store.atomic_write_json

    def write_once(path, data):
        if failure == "save" or writer.call_count == 1:
            raise OSError("save error")
        write(path, data)

    writer = Mock(side_effect=write_once)
    monkeypatch.setattr(parsed_store, "atomic_write_json", writer)
    try:
        future = reporter.submit_case_result(_context(), empty_capture())
        assert future is not None
        future.result(timeout=5)
    finally:
        reporter.shutdown()
    store.finish(0)
    parser.assert_called_once()
    assert writer.call_count == (0 if failure == "parse" else 2)
    [case] = load_session_result(tmp_path)["rounds"][0]["cases"]
    state = case["extensions"]["dynamic_model"]
    assert state["capture"] == empty_capture()
    parsed = json.loads((tmp_path / "parsed_results.json").read_bytes())
    if failure == "transient":
        assert state["analysis"] == {"status": "completed", "failed": 0}
        assert parsed["rounds"][0]["cases"][0]["log_results"] == [{"success": True}]
    else:
        assert state["analysis"] == {"status": "failed", "stage": failure, "error": f"{failure} error"}
        assert parsed["rounds"] == []


def test_invalid_capture_does_not_block_later_cases(tmp_path, session):
    store, _ = session
    reporter = DynamicResultProcessor(tmp_path, store, analysis_profile=None)
    reporter.submit_case_result(
        {**_context(), "action_stats": {"click": 1}}, {**empty_capture(), "logs": [{"path": tmp_path}]},
    )
    store.set_case(1, CaseResult("open", "test.py::open", "open", outcome="passed"))
    store.set_case(1, CaseResult("back", "test.py::back", "back", outcome="passed"))
    reporter.shutdown()
    store.finish(0)

    data = load_session_result(tmp_path)
    assert data["summary"]["passed"] == 2
    ext = data["rounds"][0]["cases"][0]["extensions"]["dynamic_model"]
    assert ext["action_stats"] == {"click": 1}
    [issue] = ext["capture"]["errors"]
    assert issue["name"] == "capture" and issue["stage"] == "save" and issue["error"]
    assert ext["capture"]["logs"] == ext["capture"]["traces"] == []


def test_case_id_conflict_is_not_a_capture_save_error(tmp_path, session):
    store, _ = session
    reporter = DynamicResultProcessor(tmp_path, store, analysis_profile=None)
    store.set_case(1, CaseResult("open", "other.py::open", "open", outcome="passed"))
    with pytest.raises(ValueError, match="ID 冲突"):
        reporter.save_capture(_context(), empty_capture())
    assert reporter.summary()["total"] == 0
