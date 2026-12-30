"""动态模型共用同一份批次范围和 Trace 采集清单。"""
import json
from unittest.mock import Mock, patch

import pytest

from exfw.models.dynamic.analyse import trace_analysis
from exfw.models.dynamic.analyse.engine import AnalyseResult
from exfw.models.dynamic.analyse.profile import AnalysisProfile
from exfw.models.dynamic.tools import patch_trace_records, reparse_case_results
from exfw.models.dynamic.report.bd_jank.archive import archive_jank_traces
from exfw.models.dynamic.report.bd_jank.selection import JankCase
from exfw.models.dynamic.report.data.execution import build_test_info
from exfw.models.dynamic.result import reader
from exfw.models.dynamic.result.models import CapturedLog, capture_files, capture_manifest
from exfw.models.dynamic.result.execution_html.loader import load_execution_data
from exfw.models.dynamic.result.reader import discover_sessions, load_session_result
from exfw.models.dynamic.tools.patch_trace_records import discover_trace_record_files
from exfw.models.dynamic.tools.reparse_case_results import reparse_task


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _session(root, serial, dynamic, batch="current"):
    case = {
        "case_name": "test_a", "case_id": "a", "nodeid": "test_case.py::test_a",
        "artifacts": {"case_dir": "round_001/a"},
        "extensions": {"dynamic_model": dynamic},
    }
    _write(root / serial / "session_result.json", {
        "extensions": {"dynamic_model": {"task_id": batch}},
        "devices": [{"name": "main", "serial": serial}],
        "rounds": [{"round": 1, "cases": [case]}],
    })
    return {"main_serial": serial, "output_dir": serial}


def _reparse_case(root):
    assert reparse_task(root, "v2.json") == 0
    saved = json.loads((root / "main/v2.json").read_text(encoding="utf-8"))
    group, = saved["rounds"]
    case, = group["cases"]
    assert (group["round"], case["case_id"], case["nodeid"]) == (1, "a", "test_case.py::test_a")
    return case


def test_all_consumers_use_moved_manifest_and_ignore_foreign_sessions(tmp_path):
    root, old = tmp_path / "copy", tmp_path / "original"
    _session(old, "main", {})
    item = _session(root, "main", {})
    item["output_dir"] = str(old / "main")
    previous = _session(root, "previous", {}, batch="another")
    wrong = _session(root, "other", {})
    wrong["main_serial"] = "mismatch"
    _session(root, "unlisted", {})
    _write(root / "task_result.json", {
        "task_id": "current", "output_dir": str(old),
        "tasks": [item, item, previous, wrong, {"main_serial": "missing", "output_dir": "missing"}],
    })
    devices = load_execution_data(root).devices
    assert [d.serial for d in devices] == ["main", "missing"]
    assert devices[0].directory == root / "main"
    assert devices[0].cases[0]["round"] == 1
    assert devices[1].session is None
    assert [s.task_dir for s in discover_sessions(root)] == [root / "main"]
    _reparse_case(root)
    assert list(tmp_path.rglob("v2.json")) == [root / "main/v2.json"]
    assert discover_trace_record_files(root) == [root / "main/session_result.json"]


def test_old_round_log_start_is_not_a_second_file_after_copy(tmp_path):
    log = {"name": "jank_log", "status": "completed", "path": "D:/original/main/round_001/logs/JankRaw.log"}
    capture = capture_manifest({"capture": {"items": [{**log, "stage": "start"}, {**log, "stage": "stop"}]}})
    logs, traces, _ = capture_files(tmp_path, capture)
    assert logs == [CapturedLog(tmp_path / "round_001/logs/JankRaw.log", "jank_log", "stop")] and not traces
    assert capture["logs"][0]["stage"] == "stop"


@pytest.mark.parametrize(("dynamic", "expected"), [
    ({}, 2),
    ({"logs": []}, 0),
    ({"capture": {"logs": [{"name": "radar", "stage": "end", "path": "round_001/a/logs/actionstats_1.txt"}],
                  "traces": [], "errors": []}}, 1),
    ({"logs": [
        {"status": "partial", "path": "round_001/a/logs/actionstats_1.txt"},
        {"status": "failed", "path": "round_001/a/logs/actionstats_2.txt"},
    ]}, 1),
])
def test_reparse_logs_respects_saved_files(tmp_path, dynamic, expected):
    entry = _session(tmp_path, "main", dynamic)
    _write(tmp_path / "task_result.json", {"tasks": [entry]})
    for number in (1, 2):
        _write(tmp_path / f"main/round_001/a/logs/actionstats_{number}.txt", {"BigData": []})
    logs = _reparse_case(tmp_path)["log_results"]
    assert [log["log_name"] for log in logs] == [f"actionstats_{n+1}.txt" for n in range(expected)]


def test_empty_capture_needs_no_artifact_directories(tmp_path):
    entry = _session(tmp_path, "main", {"capture": {"logs": [], "traces": [], "errors": []}})
    _write(tmp_path / "task_result.json", {"tasks": [entry]})
    case = _reparse_case(tmp_path)
    assert case["log_results"] == case["trace_results"] == []


@pytest.mark.parametrize(("dynamic", "selected"), [
    ({}, ["AppLaunch1.pftrace", "AppLaunch2.pftrace"]),
    ({"traces": []}, []),
    ({"traces": [
        {"name": "AppLaunch1.pftrace", "path": "round_001/a/traces/AppLaunch1.pftrace",
         "description": "启动", "available": True},
        {"name": "AppLaunch2.pftrace", "path": "round_001/a/traces/AppLaunch2.pftrace", "available": False},
    ]}, ["AppLaunch1.pftrace"]),
    ({"capture": {"logs": [], "errors": [], "traces": [
        {"name": "AppLaunch1.pftrace", "path": "round_001/a/traces/AppLaunch1.pftrace", "description": "启动"},
    ], "trace_intervals": [{"name": "AppLaunch2.pftrace", "start_time": 2}]}}, ["AppLaunch1.pftrace"]),
])
def test_reparse_and_jank_archive_respect_capture_manifest(tmp_path, monkeypatch, dynamic, selected):
    entry = _session(tmp_path, "main", dynamic)
    _write(tmp_path / "task_result.json", {"tasks": [entry]})
    traces_dir = tmp_path / "main/round_001/a/traces"
    traces_dir.mkdir(parents=True)
    for name in ("AppLaunch1.pftrace", "AppLaunch2.pftrace"):
        (traces_dir / name).touch()

    # 修改一次 profile 即可改变重解析使用的指标，不调用真实 Perfetto。
    profile = AnalysisProfile(trace={"AppLaunch": [{"metric": "exit_animation"}]}, log={})
    monkeypatch.setattr(reparse_case_results, "load_analysis_profile", lambda: profile)
    with patch.object(trace_analysis, "TraceParser") as parser_cls:
        engine = parser_cls.return_value.__enter__.return_value
        engine.trace_start, engine.trace_end, engine.trace_length = 0, 1_000_000_000, 1.0
        engine.exit_animation.return_value = AnalyseResult(success=True, data=[])
        traces = _reparse_case(tmp_path)["trace_results"]
    assert engine.exit_animation.call_count == len(selected)
    assert [t["trace_name"] for t in traces] == selected
    assert all(t["metric"] == "exit_animation" and t["success"] for t in traces)
    if capture_manifest(dynamic).get("traces"):
        assert traces[0]["scene"] == "启动"
    archive_jank_traces(discover_sessions(tmp_path), {JankCase("main", 1, "test_a", "animator", "a")})
    assert sorted(p.name for p in (tmp_path / "main/bd_jank/animator").iterdir()) == selected


def test_reparse_and_archive_use_declared_paths_without_scanning(tmp_path):
    trace = {"name": "AppLaunch.pftrace", "path": "round_001/a/traces/actual/AppLaunch.pftrace"}
    log = {"name": "radar", "path": "round_001/a/logs/actual/actionstats_1.txt"}
    capture = {"logs": [log], "traces": [trace], "errors": []}
    entry = _session(tmp_path, "main", {"capture": capture})
    _write(tmp_path / "task_result.json", {"tasks": [entry]})
    root = tmp_path / "main"
    _write(root / trace["path"], "wanted")
    _write(root / "round_001/a/traces" / trace["name"], "stale")
    _write(root / log["path"], {"BigData": []})
    sessions = discover_sessions(tmp_path)

    with (
        patch("pathlib.Path.rglob", side_effect=AssertionError("Trace 清单无需扫描")),
        patch("pathlib.Path.iterdir", side_effect=AssertionError("日志和归档无需扫描")),
        patch.object(trace_analysis, "TraceParser") as parser_cls,
    ):
        engine = parser_cls.return_value.__enter__.return_value
        engine.trace_start, engine.trace_end, engine.trace_length = 0, 1_000_000_000, 1.0
        engine.startup_transition.return_value = AnalyseResult(success=True, data=[])
        case = _reparse_case(tmp_path)
        assert len(case["log_results"]) == len(case["trace_results"]) == 1
        assert case["log_results"][0]["log_file"] == str(root / log["path"])
        assert parser_cls.call_args.kwargs["trace_file"] == str(root / trace["path"])
        archive_jank_traces(sessions, {JankCase("main", 1, "test_a", "animator", "a")})
    assert json.loads((root / "bd_jank/animator/AppLaunch.pftrace").read_text()) == "wanted"


def test_report_keeps_discarded_interval_but_patcher_only_updates_delivered_trace(tmp_path):
    trace = {"name": "AppLaunch.pftrace", "path": "round_001/a/traces/AppLaunch.pftrace", "start_time": 0}
    interval = {"name": "AppExit.pftrace", "start_time": 3}
    capture = {"logs": [], "traces": [trace], "trace_intervals": [interval], "errors": []}
    _session(tmp_path, "main", {"capture": capture})
    root = tmp_path / "main"
    _write(root / trace["path"], {})
    bounds = patch_trace_records.TraceBounds(0, 0, 1_000_000_000, 2_000_000_000, 1_000_000_000)
    with patch.object(patch_trace_records, "query_trace_bounds", return_value=bounds):
        result = patch_trace_records.patch_trace_records_file(
            records_file=root / "session_result.json", trace_processor="", backup=False, dry_run=False, workers=1,
        )
    assert result["total"] == result["patched"] == 1
    rows = build_test_info(discover_sessions(tmp_path), [], None, "local")["trace_records"]
    assert [(r["trace_name"], r["start_time"], r["trace_path"]) for r in rows] == [
        (trace["name"], 1, trace["path"]), (interval["name"], 3, None),
    ]


@pytest.mark.parametrize("status", ["completed", "pending"])
def test_session_read_preserves_saved_status_without_reading_details(tmp_path, monkeypatch, status):
    extensions = {"dynamic_model": {"analysis": {"status": status}}}
    case = {"case_id": "a", "nodeid": "test_a"}
    session = {
        "extensions": {"dynamic_model": {"local_run_id": "run"}},
        "rounds": [{"round": 1, "extensions": extensions, "cases": [{**case, "extensions": extensions}]}],
    }
    path = tmp_path / "session_result.json"
    _write(path, session)
    logs = [{"success": False}]
    parsed = {**case, "log_results": logs, "trace_results": []}
    _write(tmp_path / "parsed_results.json", {
        "local_run_id": "run", "rounds": [{"round": 1, "round_logs": logs, "cases": [parsed]}],
    })
    read = Mock(wraps=reader._load_object)
    monkeypatch.setattr(reader, "_load_object", read)

    assert load_session_result(tmp_path) == session
    read.assert_called_once_with(path)


def test_jank_archive_failure_does_not_skip_next_device(tmp_path, capsys):
    _session(tmp_path, "A", {})
    (tmp_path / "A/bd_jank").touch()  # 同名文件阻止 A 创建归档目录。
    trace = {"name": "AppLaunch.pftrace", "path": "round_001/a/traces/AppLaunch.pftrace"}
    _session(tmp_path, "B", {"capture": {"traces": [trace]}})
    _write(tmp_path / "B" / trace["path"], "B")

    archive_jank_traces(discover_sessions(tmp_path), {JankCase("B", 1, "test_a", "animator", "a")})

    error = capsys.readouterr().err
    assert "设备 A" in error and "归档目标不是普通目录" in error
    assert json.loads((tmp_path / "B/bd_jank/animator/AppLaunch.pftrace").read_text()) == "B"
