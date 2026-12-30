"""动态任务按开关检查和复用 profile，同一日志的各指标独立解析。"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from exfw.aw.device import AdbCommands
from exfw.models.dynamic.analyse import log_analysis, profile as analysis, trace_analysis
from exfw.models.dynamic.analyse.engine import AnalyseResult
from exfw.models.dynamic.analyse.service import AnalysisService
from exfw.models.dynamic.capture import profile as capture
from exfw.models.dynamic.capture.service import DynamicModelCaptureService
from exfw.models.dynamic.config import DynamicModelConfig
from exfw.models.dynamic.result import DynamicResultProcessor
from exfw.models.dynamic.result.models import analysis_status, capture_files
from exfw.models.dynamic.runner import config as runner


@pytest.mark.parametrize("settings,expected", [
    (DynamicModelConfig().for_debug(), []),
    (DynamicModelConfig.model_validate({"capture": {"enabled": False}}), []),
    (DynamicModelConfig.model_validate({"analysis": {"enabled": False}}), ["capture"]),
    (DynamicModelConfig(), ["capture", "analyse"]),
])
def test_services_reuse_only_enabled_profiles(tmp_path, monkeypatch, settings, expected):
    reads = []
    read_text = Path.read_text

    def record(path, *args, **kwargs):
        if path.name == "profile.yaml":
            reads.append(path.parent.name)
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", record)
    profiles = settings.prepare()
    assert (profiles.capture is not None) == ("capture" in expected)
    assert (profiles.analysis is not None) == ("analyse" in expected)
    if profiles.capture:
        assert DynamicModelCaptureService(adb=AdbCommands("A"), profile=profiles.capture).profile is profiles.capture
    processor = DynamicResultProcessor(tmp_path, Mock(), analysis_profile=profiles.analysis)
    processor.shutdown()
    assert reads == expected


@pytest.mark.parametrize("module,content,reason", [
    (capture, None, None),
    (capture, "round_start: [", None),
    (capture, "round_start: []\nround_end: []\ncase_start: [radar]\ncase_end: []", "radar"),
    (capture, "round_start: []\nround_end: []\ncase_start: []\ncase_end: [io_stat, io_stat]", "重复"),
    (capture, "round_start: [proc_memory]\nround_end: []\ncase_start: []\ncase_end: []", "round_start.0"),
    (analysis, "trace: {}\nlog: {}\nlog: {}", "重复"),
    (analysis, "trace: {AppClick: [{metric: click_transition, wrong: 1}]}\nlog: {}", "trace.AppClick.0.wrong"),
    (analysis, "trace: {CameraPhoto: [{metric: startup_transition, params: {from_ap: camera}}]}\nlog: {}", "from_ap"),
    (analysis, "trace: {Swipe: [{metric: swipe_offscreen, params: {package: demo}}]}\nlog: {}", "activity"),
    (analysis, "trace: {Open: [{metric: _private}]}\nlog: {}", "trace.Open.0.metric"),
    (analysis, "trace: {}\nlog: {log: [missing_method]}", "missing_method"),
])
def test_runner_rejects_invalid_profile_before_device_io(tmp_path, monkeypatch, module, content, reason):
    project = tmp_path / "project.yaml"
    project.write_text(
        "execution: {name: preflight, output_dir: outputs}\n"
        "testbeds: {lab: {devices: [{name: main, serial: OFFLINE, driver: adb}]}}\n"
        "test_models: {dynamic_model: {runner: {case_dir: '.'}}}\n", encoding="utf-8",
    )
    monkeypatch.setattr(module, "__file__", str(tmp_path / "profile.py"))
    path = tmp_path / "profile.yaml"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(runner, "read_batch_builds", lambda specs: pytest.fail("提前访问设备"))
    with pytest.raises(FileNotFoundError if content is None else ValueError) as caught:
        runner.load_dynamic_runner_plan(project)
    assert str(path) in str(caught.value)
    if reason is not None:
        assert reason in str(caught.value)
    assert not (tmp_path / "outputs").exists()


@pytest.mark.parametrize("error", [ValueError("bad data"), TypeError("bad argument")])
@patch.object(log_analysis, "LogParser")
def test_log_metric_exception_preserves_other_metrics(parser_cls, error):
    parser = parser_cls.return_value.__enter__.return_value
    parser.parse_animation_jank.return_value = Mock(success=True, data={"time": 10})
    parser.parse_fling_jank.side_effect = error
    parser.parse_fluency_fling_jank.return_value = Mock(success=True, data={"time": 20})
    metrics = ["parse_animation_jank", "parse_fling_jank", "parse_fluency_fling_jank"]

    result = log_analysis.parse_log_file(Path("actionstats.bd"), metrics)

    parser_cls.assert_called_once()
    parser_cls.return_value.__exit__.assert_called_once()
    assert result["success"] is True
    assert result["data"] == {"parse_animation_jank": {"time": 10}, "parse_fluency_fling_jank": {"time": 20}}
    assert "parse_fling_jank" in result["error"] and str(error) in result["error"]
    assert analysis_status([result], []) == {"status": "partial", "failed": 1}


@patch.object(log_analysis, "LogParser")
def test_log_metric_failures_and_file_failure(parser_cls):
    context = parser_cls.return_value
    parser = context.__enter__.return_value
    parser.first.side_effect = ValueError("bad data")
    parser.second.return_value = Mock(success=False, error="invalid format")
    result = log_analysis.parse_log_file(Path("test.log"), ["first", "second"])
    parser.second.assert_called_once_with()
    assert result["success"] is False and result["data"] == {}
    assert all(text in result["error"] for text in ("first", "bad data", "second", "invalid format"))
    assert analysis_status([result], []) == {"status": "failed", "failed": 1}

    context.__enter__.side_effect = OSError("unreadable")
    result = log_analysis.parse_log_file(Path("proc_memory_start.txt"), ["parse_proc_memory"])
    assert result["success"] is False and result["data"] is None
    assert result["stage"] == "start"
    assert "unreadable" in result["error"]


def test_submit_failure_keeps_other_files_and_sorted_results(tmp_path, monkeypatch):
    names = ["actionstats_3.bd", "ActionStats_1.txt", "actionstats_2.log"]
    for name in names:
        (tmp_path / name).write_text('{"BigData":[]}', encoding="utf-8")

    with ThreadPoolExecutor(max_workers=1) as pool:
        submit = pool.submit
        attempts = 0

        def reject_second(*args, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 2:
                raise RuntimeError("submission rejected")
            return submit(*args, **kwargs)

        monkeypatch.setattr(pool, "submit", reject_second)
        service = AnalysisService(pool, profile=analysis.load_analysis_profile())
        logs, traces = service.parse(tmp_path, None, "Honor")

    assert traces == []
    assert [row["log_name"] for row in logs] == sorted(names)
    assert analysis_status(logs, traces) == {"status": "partial", "failed": 1}
    failed, = (row for row in logs if not row["success"])
    assert "submission rejected" in failed["error"]
    assert sum(row["success"] for row in logs) == 2


def test_manifest_controls_log_selection_and_stage(tmp_path):
    (tmp_path / "io_stat_end_123.txt").write_text("MemFree: 0 kB\n", encoding="utf-8")
    capture = {"logs": [
        {"name": "proc_memory", "stage": "start", "path": "io_stat_end_123.txt"},
        {"name": "dmesg_log", "stage": "stop", "path": "actionstats_42.txt"},
    ]}
    logs, _, _ = capture_files(tmp_path, capture)
    with ThreadPoolExecutor(max_workers=1) as pool:
        rows, _ = AnalysisService(pool, profile=analysis.load_analysis_profile()).parse(logs, [], "Honor")
    row, = rows
    assert row["stage"] == "start"
    assert row["data"]["parse_proc_memory"]["/proc/meminfo.MemFree"] == 0


def test_unreadable_declared_files_are_failed_not_skipped(tmp_path):
    capture = {
        "logs": [{"name": "proc_memory", "stage": "end", "path": "snapshot.txt"}],
        "traces": [{"name": "AppLaunch.pftrace", "path": "AppLaunch.pftrace"}],
    }
    logs, traces, _ = capture_files(tmp_path, capture)
    with ThreadPoolExecutor(max_workers=1) as pool:
        service = AnalysisService(pool, profile=analysis.load_analysis_profile())
        logs, traces = service.parse(logs, traces, "Honor")
    assert analysis_status(logs, traces) == {"status": "failed", "failed": 2}
    assert logs[0]["stage"] == "end" and logs[0]["error"]
    assert traces[0]["trace_info"] is None and traces[0]["error"]


@patch.object(trace_analysis, "TraceParser")
def test_nested_trace_uses_longest_matching_rule_and_sorts_metrics(parser_cls, tmp_path):
    profile = analysis.AnalysisProfile(log={}, trace={
        "App": [{"metric": "exit_animation"}],
        "AppLaunch": [{"metric": "startup_transition"}, {"metric": "click_transition"}],
        "AppLaunchSkip": [],
    })
    nested = tmp_path / "nested"
    nested.mkdir()
    for name in ("AppLaunch.pftrace", "AppLaunchSkip.pftrace", "applaunch.pftrace"):
        (nested / name).touch()
    parser = parser_cls.return_value.__enter__.return_value
    parser.trace_start, parser.trace_end, parser.trace_length = 0, 1_000_000_000, 1.0
    item = Mock()
    item.to_dict.return_value = {"response_time": 100}
    parser.startup_transition.return_value = AnalyseResult(success=True, data=[item])
    parser.click_transition.return_value = AnalyseResult(success=True, data=[])

    with ThreadPoolExecutor(max_workers=1) as pool:
        logs, traces = AnalysisService(pool, profile=profile).parse(None, tmp_path, "Honor")

    assert logs == []
    assert all(row["success"] for row in traces)
    assert [(row["trace_name"], row["metric"], row["data"]) for row in traces] == [
        ("AppLaunch.pftrace", "click_transition", []),
        ("AppLaunch.pftrace", "startup_transition", [{"response_time": 100}]),
    ]
