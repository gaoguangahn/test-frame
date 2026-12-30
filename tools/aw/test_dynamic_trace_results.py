"""离线验证跨用例 Trace 恢复、保存和解析范围。"""
from contextlib import contextmanager
from inspect import unwrap
import json
from types import SimpleNamespace
from unittest.mock import DEFAULT, Mock

import numpy as np
import pytest

from exfw.aw.device import AdbCommands
from exfw.aw.trace import collector
from exfw.common.json_file import atomic_write_json
from exfw.models.dynamic.analyse import service as analysis_service
from exfw.models.dynamic.analyse.profile import load_analysis_profile
from exfw.models.dynamic.base_case import DynamicCase
from exfw.models.dynamic.capture.profile import CaptureProfile
from exfw.models.dynamic.capture.service import DynamicModelCaptureService
from exfw.models.dynamic.dynamic_pytest.fixtures.capture import dynamic_case_capture
from exfw.models.dynamic.result.processor import DynamicResultProcessor
from exfw.pytest_framework.core.artifacts import build_case_artifacts
from exfw.pytest_framework.core.runtime import DeviceSpec, RunConfig
from exfw.pytest_framework.result.models import CaseResult
from exfw.pytest_framework.result.store import SessionResultStore


@pytest.fixture
def capture(monkeypatch):
    device = Mock()
    device.shell2.return_value = Mock(returncode=0, output="")
    monkeypatch.setattr(collector.adbutils.adb, "device", lambda serial: device)
    monkeypatch.setattr(collector, "setup_trace_environment", lambda serial: None)
    monkeypatch.setattr(collector, "start_perfetto", lambda device, path: 42)
    profile = CaptureProfile(round_start=[], round_end=[], case_start=[], case_end=[])
    service = DynamicModelCaptureService(adb=AdbCommands("A"), profile=profile)
    aw = service._trace_collector

    def pull(*, serial, local_dir):
        local_dir.mkdir(parents=True)
        for record in aw.completed_trace_records(serial):
            (local_dir / record.trace_path.rsplit("/", 1)[-1]).write_bytes(b"trace")
        (local_dir / "old_AppLaunch.pftrace").touch()
        return local_dir

    monkeypatch.setattr(aw, "pull_trace_directory", Mock(side_effect=pull))
    return service, aw


def test_trace_rejects_a_different_bed_before_device_io(capture, monkeypatch):
    service, aw = capture
    tracer = service.create_tracer(case_name="test_open", round_no=1)
    device = Mock()
    monkeypatch.setattr(collector.adbutils.adb, "device", device)
    with pytest.raises(ValueError, match="A.*B"):
        with tracer.collect("B", "AppLaunch1"):
            pytest.fail("错误设备不应进入采集")
    device.assert_not_called()
    assert aw.completed_trace_records("A") == aw.completed_trace_records("B") == ()


@pytest.mark.parametrize(("file", "reason"), [
    (None, "文件缺失"), (b"", "文件为空"), (b"trace", None),
])
def test_only_current_failed_block_is_discarded(tmp_path, capture, monkeypatch, file, reason):
    service, aw = capture
    monkeypatch.setattr(collector, "stop_perfetto", Mock())
    monkeypatch.setattr(aw, "delete_trace", Mock(return_value=False))
    service.prepare_case(logs_dir=tmp_path / "logs")
    with aw.collect("A", "AppLaunch1"):
        pass
    with pytest.raises(AssertionError, match="click"):
        with aw.collect("A", "AppClick1"):
            raise AssertionError("click")

    directory = tmp_path / "traces"
    directory.mkdir()
    if file is not None:
        (directory / "AppLaunch1.pftrace").write_bytes(file)
    # 模拟删除失败后仍残留文件，不能解析主动丢弃的采集。
    (directory / "AppClick1.pftrace").write_bytes(b"discarded")
    aw.pull_trace_directory.side_effect = None
    aw.pull_trace_directory.return_value = directory
    result, _ = service.finish_case(
        logs_dir=tmp_path / "logs", traces_dir=directory, root_dir=tmp_path, time_context=None,
    )
    assert [t["path"] for t in result["traces"]] == ([] if reason else ["traces/AppLaunch1.pftrace"])
    assert [t["name"] for t in result["trace_intervals"]] == (
        ["AppLaunch1.pftrace", "AppClick1.pftrace"] if reason else ["AppClick1.pftrace"]
    )
    assert all("path" not in t and t["end_time"] >= t["start_time"] for t in result["trace_intervals"])
    if reason:
        [error] = result["errors"]
        assert error["trace"] == "AppLaunch1.pftrace" and reason in error["error"]
    else:
        assert not result["errors"]


def test_unconfirmed_exit_keeps_original_error_and_recovers_only_for_next_case(tmp_path, capture, monkeypatch):
    service, aw = capture
    stop = Mock(side_effect=[TimeoutError("offline"), TimeoutError("offline"), None, None])
    monkeypatch.setattr(collector, "stop_perfetto", stop)

    def finish(name):
        return service.finish_case(logs_dir=tmp_path / name / "logs",
                                   traces_dir=tmp_path / name / "traces", root_dir=tmp_path, time_context=None)

    service.prepare_case(logs_dir=tmp_path / "first/logs")
    with aw.collect("A", "first"):
        pass
    result, first = finish("first")
    assert [e["stage"] for e in result["errors"]] == ["pull", "collect"]
    assert "offline" in result["errors"][-1]["error"]
    assert not result["traces"] and aw.is_trace_active("A")
    aw.pull_trace_directory.assert_not_called()

    # 模拟第一条结果没写入成功，不能把它的记录一并确认或算到第二条。
    service.prepare_case(logs_dir=tmp_path / "second/logs")
    with aw.collect("A", "second"):
        pass
    result, second = finish("second")
    assert not result["errors"] and "trace_intervals" not in result
    assert [t["path"] for t in result["traces"]] == ["second/traces/second.pftrace"]
    service.acknowledge_traces(second)
    assert aw.completed_trace_records("A") == first


@pytest.mark.parametrize("retry", [False, True])
def test_incomplete_trace_excluded_from_analysis_and_capture_saved_before_ack(tmp_path, capture, monkeypatch, retry):
    service, aw = capture
    monkeypatch.setattr(collector, "stop_perfetto",
                        Mock(side_effect=[collector.IncompleteTraceError("强制停止"), None]))
    specs = (DeviceSpec("main", "A", None, "adb"),)
    store = SessionResultStore(RunConfig(tmp_path / "project.yaml", "lab", specs, tmp_path,
                                         artifact_layout="round"))

    def parse_trace(path, config, brand="Honor"):
        return {"trace_name": path.name, "trace_file": str(path), "metric": config["metric"], "success": True}

    monkeypatch.setattr(analysis_service, "parse_trace_file", parse_trace)
    reporter = DynamicResultProcessor(tmp_path, store, analysis_profile=load_analysis_profile())
    artifacts = build_case_artifacts(output_dir=tmp_path, round_no=1, nodeid="test_open")
    context: dict = dict(round=1, case_id=artifacts.case_id, case="test_open", nodeid="test_open")
    saved = []
    acknowledge = service.acknowledge_traces
    process = reporter.process_artifacts
    write = Mock(wraps=atomic_write_json, side_effect=[OSError("busy"), DEFAULT] if retry else None)

    def check_saved(snapshot):
        data = json.loads(store.path.read_text(encoding="utf-8"))
        saved.append(data["rounds"][0]["cases"][0]["extensions"]["dynamic_model"])
        acknowledge(snapshot)

    def check_ack(context, manifest):
        assert aw.completed_trace_records("A") == ()
        return process(context, manifest)

    monkeypatch.setattr("exfw.pytest_framework.result.store.atomic_write_json", write)
    monkeypatch.setattr(service, "acknowledge_traces", check_saved)
    monkeypatch.setattr(reporter, "process_artifacts", check_ack)
    try:
        with contextmanager(unwrap(dynamic_case_capture))(
            {"serial": "A"}, None, artifacts, None, context, service, reporter,
        ):
            for name in ("AppLaunch1", "AppLaunch2"):
                with aw.collect("A", name):
                    pass
            context["action_stats"] = {"click": 2}
            context["failure_scene"] = {"activity": "MainActivity"}
    finally:
        reporter.shutdown()
    assert write.call_count == (2 if retry else 1)
    assert saved[0]["action_stats"] == {"click": 2}
    assert saved[0]["failure_scene"] == {"activity": "MainActivity"}
    assert saved[0]["analysis"]["status"] == "pending"
    manifest = saved[0]["capture"]
    assert [t["trace"] for t in manifest["errors"]] == ["AppLaunch1.pftrace"]
    assert [t["name"] for t in manifest["traces"]] == ["AppLaunch2.pftrace"]
    assert [t["name"] for t in manifest["trace_intervals"]] == ["AppLaunch1.pftrace"]
    assert reporter._parsed is not None
    parsed = reporter._parsed.data.rounds[0].cases[0].trace_results
    assert [(item["trace_name"], item["metric"], item["success"]) for item in parsed] == [
        ("AppLaunch2.pftrace", "startup_transition", True),
    ]


@pytest.mark.parametrize("failure", ["disk", "invalid"])
def test_failed_manifest_write_keeps_capture_until_pytest_saves_case(tmp_path, capture, monkeypatch, failure):
    service, aw = capture
    monkeypatch.setattr(collector, "stop_perfetto", Mock())
    store = SessionResultStore(RunConfig(tmp_path / "project.yaml", "lab", (), tmp_path, artifact_layout="round"))
    store.initialize()
    before = store.path.read_bytes()
    artifacts = build_case_artifacts(output_dir=tmp_path, round_no=1, nodeid="test_open")
    context: dict = dict(round=1, case_id=artifacts.case_id, case="test_open", nodeid="test_open")
    reporter = DynamicResultProcessor(tmp_path, store, analysis_profile=load_analysis_profile())
    reporter.process_artifacts = Mock()
    write = Mock(wraps=atomic_write_json)
    if failure == "disk":
        write.side_effect = OSError("disk full")
    try:
        with monkeypatch.context() as patch:
            patch.setattr("exfw.pytest_framework.result.store.atomic_write_json", write)
            with contextmanager(unwrap(dynamic_case_capture))(
                {"serial": "A"}, None, artifacts, None, context, service, reporter,
            ):
                with aw.collect("A", "AppLaunch", description=tmp_path if failure == "invalid" else "启动"):
                    pass
                context["action_stats"] = {"click": 1}
                context["failure_scene"] = {"package": "app"}
        assert write.call_count == (2 if failure == "disk" else 1)
        assert store.path.read_bytes() == before
        assert len(aw.completed_trace_records("A")) == 1
        reporter.process_artifacts.assert_not_called()
        store.set_case(1, CaseResult(artifacts.case_id, "test_open", "test_open", outcome="failed"))
    finally:
        reporter.shutdown()

    [case] = json.loads(store.path.read_text(encoding="utf-8"))["rounds"][0]["cases"]
    assert case["outcome"] == "failed"
    data = case["extensions"]["dynamic_model"]
    assert data["analysis"]["status"] == "not_run"
    assert data["action_stats"] == {"click": 1}
    assert data["failure_scene"] == {"package": "app"}
    manifest = data["capture"]
    [error] = manifest["errors"]
    assert error["stage"] == "save" and error["error"]
    assert not manifest["logs"]
    if failure == "invalid":
        assert not manifest["traces"]
    else:
        assert error["error"] == "disk full"
        assert [t["name"] for t in manifest["traces"]] == ["AppLaunch.pftrace"]


@pytest.mark.parametrize("failed_step", ["finish", "save", "ack"])
def test_capture_release_and_submission_follow_saved_manifest(tmp_path, failed_step):
    artifacts = build_case_artifacts(output_dir=tmp_path, round_no=1, nodeid="test_open")
    service, reporter = Mock(), Mock(spec=DynamicResultProcessor)
    manifest = {
        "logs": [{"name": "log", "stage": "end", "path": "logs/a.log"}],
        "traces": [{"name": "a.pftrace", "path": "traces/a.pftrace"}],
        "errors": [{"name": "other", "stage": "end", "error": "offline"}],
    }
    service.finish_case.return_value = (manifest, ("trace",))
    if failed_step == "finish":
        service.finish_case.side_effect = TimeoutError("offline")
    elif failed_step == "ack":
        service.acknowledge_traces.side_effect = RuntimeError("ack failed")
    reporter.save_capture.return_value = failed_step != "save"

    context = {}
    with contextmanager(unwrap(dynamic_case_capture))(
        {"serial": "A"}, None, artifacts, None, context, service, reporter,
    ):
        context["action_stats"] = {"click": 2}
        context["failure_scene"] = {"package": "app"}
    expected = {"serial": "A", "action_stats": {"click": 2}, "failure_scene": {"package": "app"}}
    if failed_step == "finish":
        reporter.record_capture_failure.assert_called_once_with(expected, "finish", service.finish_case.side_effect)
        reporter.save_capture.assert_not_called()
        service.acknowledge_traces.assert_not_called()
        reporter.process_artifacts.assert_not_called()
        return

    reporter.save_capture.assert_called_once_with(expected, manifest)
    reporter.record_capture_failure.assert_not_called()
    if failed_step == "save":
        service.acknowledge_traces.assert_not_called()
        reporter.process_artifacts.assert_not_called()
    else:
        service.acknowledge_traces.assert_called_once_with(("trace",))
        reporter.process_artifacts.assert_called_once_with(expected, manifest)


def test_step_and_failure_screenshots_use_jpeg(tmp_path):
    case = DynamicCase()
    case.case_artifacts = build_case_artifacts(output_dir=tmp_path, round_no=1, nodeid="test_open")
    case.test_logger = Mock()
    case._step_index = 0
    case._dynamic_device = Mock()
    case.device.screenshot.return_value = np.zeros((8, 8, 3), dtype=np.uint8)

    step = case.step("打开应用", screenshot=True)
    for relative in (step["screenshot_path"], case.capture_failure_screenshot()):
        path = case.case_artifacts.case_dir / relative
        assert path.suffix == ".jpg" and path.read_bytes().startswith(b"\xff\xd8\xff")


def test_screenshot_directory_error_does_not_interrupt_step(tmp_path):
    case = DynamicCase()
    case.case_artifacts = build_case_artifacts(output_dir=tmp_path, round_no=1, nodeid="test_open")
    case.test_logger = Mock()
    case._step_index = 0
    case.case_artifacts.case_dir.mkdir(parents=True)
    (case.case_artifacts.case_dir / "pictures").touch()

    step = case.step("打开应用", screenshot=True)
    assert step["description"] == "打开应用" and "screenshot_path" not in step
    case.test_logger.exception.assert_called_once()


@pytest.mark.parametrize("status, debug_scene", [
    ("disabled", None), ("disabled", {"screenshot": "debug/scene.png"}), ("failed", None),
])
def test_missing_manifest_keeps_failure_scene_and_final_actions(tmp_path, status, debug_scene):
    artifacts = build_case_artifacts(output_dir=tmp_path, round_no=1, nodeid="test_open")
    request = SimpleNamespace(node=SimpleNamespace(name="test_open"))
    case = DynamicCase()
    case.current_round = 1
    case.case_artifacts = artifacts
    case._failure_scene = Mock(return_value={"activity": "MainActivity"})
    store = SessionResultStore(RunConfig(tmp_path / "project.yaml", "lab", (), tmp_path, artifact_layout="round"))
    reporter = DynamicResultProcessor(tmp_path, store, analysis_profile=None)
    context = dict(round=1, case_id=artifacts.case_id, case="test_open", nodeid="test_open")
    service = None
    if status == "failed":
        service = Mock()
        service.finish_case.side_effect = TimeoutError("offline")
    inject = contextmanager(unwrap(DynamicCase._inject_dynamic_model_context))
    with contextmanager(unwrap(dynamic_case_capture))(
        {"serial": "A"}, None, artifacts, None, context, service, reporter,
    ):
        with inject(case, request, None, None, Mock(), context, Mock(), service, None):
            case.device.click(text="搜索")
            request.node._dynamic_capture_failure(debug_scene)
            case.device.click(text="清理")
        assert not hasattr(request.node, "_dynamic_capture_failure")
        assert store.get_case(1, artifacts.case_id) is None
    reporter.shutdown()

    assert case._failure_scene.call_count == (1 if debug_scene is None else 0)
    assert not store.path.exists()
    store.set_case(1, CaseResult(artifacts.case_id, "test_open", "test_open", outcome="failed"))
    [result] = json.loads(store.path.read_bytes())["rounds"][0]["cases"]
    data = result["extensions"]["dynamic_model"]
    errors = [{"name": "capture", "stage": "finish", "error": "offline"}] if status == "failed" else []
    assert data["capture"] == {"logs": [], "traces": [], "errors": errors}
    assert data["action_stats"] == {"click": 2}
    assert data["failure_scene"] == (debug_scene or {"activity": "MainActivity"})
