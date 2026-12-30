"""Offline integration regressions for DynamicCase execution and local results."""

import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml


_CONFTEST = r'''
import json
from contextlib import contextmanager
from pathlib import Path
import socket
import subprocess
from unittest.mock import Mock

import numpy as np
import pytest

from exfw.aw.device import AdbDriver
from exfw.common.json_file import atomic_write_json
from exfw.models.dynamic.capture.trace import DynamicTraceCollector
from exfw.models.dynamic.result import parsed_store
from exfw.models.dynamic.dynamic_pytest import runtime
from exfw.models.dynamic.dynamic_pytest.fixtures import time_sync
from exfw.models.dynamic.analyse import service as analysis
from exfw.models.dynamic.upload.service import ReportClient
from exfw.pytest_framework.result import store

pytest_plugins = ["exfw.pytest_framework.plugin",
                  "exfw.models.dynamic.dynamic_pytest.plugin"]
events = []
session_writes = []


def record(name):
    events.append(name)


def record_write(path, value):
    atomic_write_json(path, value)
    record(path.name)
    if path.name == "session_result.json":
        # Observe the committed file, independent of later in-memory changes.
        session_writes.append(json.loads(path.read_text(encoding="utf-8")))


store.atomic_write_json = parsed_store.atomic_write_json = record_write


def denied(*args, **kwargs):
    record("external_io")
    raise AssertionError("offline smoke test forbids real devices/network/processes")


# Guards apply even if a future fixture accidentally bypasses the simulated driver.
socket.socket.connect = denied
socket.create_connection = denied
subprocess.Popen = denied
AdbDriver.connect = denied


class CaptureService:
    def __init__(self, adb, profile):
        self.adb = adb
        record("capture_init")

    @contextmanager
    def collect(self, **kwargs):
        record("trace_start")
        try:
            yield "offline.trace"
        finally:
            record("trace_stop")

    def create_tracer(self, **kwargs):
        return DynamicTraceCollector(collector=self, **kwargs)

    def prepare_case(self, **kwargs):
        record("case_start")

    def finish_case(self, **kwargs):
        record("case_stop")
        traces = []
        if "trace_start" in events:
            path = (kwargs["traces_dir"] / "AppClick1.pftrace").relative_to(kwargs["root_dir"])
            traces.append({"name": path.name, "path": path.as_posix(), "description": "offline action"})
        return {"logs": [], "traces": traces, "errors": []}, ()

    def acknowledge_traces(self, *args):
        record("trace_ack")

    def start_round_capture(self, **kwargs):
        record("round_start")

    def stop_round_capture(self, *, root_dir):
        record("round_stop")
        return {"logs": [], "traces": [], "errors": []}


runtime.DynamicModelCaptureService = CaptureService


def sample_time(*args, **kwargs):
    record("device_time")
    return None


time_sync.capture_android_device_time_context = sample_time


class AnalysisService:
    def __init__(self, executor, profile):
        record("analysis_init")

    def parse(self, log_path, trace_path, brand, **kwargs):
        record("analysis_parse")
        return [{"success": True}], [{"success": True}] if trace_path else []


analysis.AnalysisService = AnalysisService


def offline_put(self, path, payload):
    if path.startswith("/tasks/") and path.count("/") == 2:
        record("upload_start")
        record("result_dir=" + payload["result_dir"])
    elif path.startswith("/devices/") and path.endswith("/completion"):
        record("upload_session")
        record("device_status=" + payload["status"])
    elif path.endswith("/logs"):
        record("upload_round")
    elif "/cases/" in path:
        record("upload_case")
        record("upload_capture=" + payload["capture_status"])
    return {"id": "offline", "report_id": "offline-report"}


ReportClient.put = offline_put


@pytest.fixture(scope="session")
def devices():
    driver = Mock(serial="OFFLINE-CAPTURE-ONLY", model="Offline", brand="Offline")
    driver.get_detail_info.return_value = {"model": "Offline"}
    driver.top_activity.return_value = ("offline.app", "offline.Main")
    driver.screenshot.return_value = np.zeros((8, 8, 3), dtype=np.uint8)
    driver.get_screen_size.return_value = (8, 8)
    driver.dump_ui_hierarchy.return_value = '<hierarchy><node password="false" /></hierarchy>'
    driver.click.side_effect = lambda **kwargs: record("device_click")
    yield {"main": driver}
    record("device_closed")


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    history = {"events": events, "session_writes": session_writes}
    Path(__file__).with_name("events.json").write_text(json.dumps(history), encoding="utf-8")
'''

_CASE = '''
from pathlib import Path
from exfw.models.dynamic import DynamicCase


class TestCaptureMode(DynamicCase):
    def test_body(self):
        try:
            with self.tracer.collect(self.device.serial, "AppClick1", description="offline action"):
                self.step("inside collect", screenshot=False)
                self.device.click(point=(2, 3))
                Path(__file__).with_name("body.txt").write_text("executed", encoding="utf-8")
                if {fail!r}:
                    raise RuntimeError("business failure inside collect")
            self.step("after collect", screenshot=False)
        finally:
            Path(__file__).with_name("finally.txt").write_text("finished", encoding="utf-8")
'''


def _run(tmp_path, *, mode, fail=False, rounds=None, yaml_rounds=1):
    """Run real EXFW hooks in a fresh interpreter, with only I/O boundaries replaced."""
    dynamic_config: dict = {"steps": {"screenshot": False}}
    if mode != "default":
        dynamic_config.update(
            capture={"enabled": mode in ("debug", "analysis", "upload")},
            analysis={"enabled": True},
            upload={"enabled": mode in ("debug", "status_only", "upload")},
        )
    else:
        dynamic_config.update(analysis={"enabled": False}, upload={"enabled": False})
    if mode == "upload":
        dynamic_config["upload"]["remote_output_dir"] = r"\\nas\reports"
    config = {
        "execution": {"name": "capture-smoke", "output_dir": "outputs"},
        "testbeds": {"offline": {"devices": [
            {"name": "main", "serial": "OFFLINE-CAPTURE-ONLY", "driver": "adb"},
        ]}},
        "test_models": {"dynamic_model": dynamic_config},
    }
    if yaml_rounds is not None:
        config["execution"]["rounds"] = 2 if mode == "debug" else yaml_rounds
    config_file = tmp_path / "project.yaml"
    config_text = yaml.safe_dump(config)
    config_file.write_text(config_text, encoding="utf-8")
    (tmp_path / "conftest.py").write_text(_CONFTEST, encoding="utf-8")
    (tmp_path / "test_case.py").write_text(_CASE.format(fail=fail), encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    command = [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider"]
    if mode == "debug":
        command += ["-p", "exfw.debug.plugin"]
    if rounds is not None:
        command += ["--exfw-rounds", str(rounds)]
    command += ["--project-config", str(config_file), "--testbed", "offline", "test_case.py"]
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": "",
           "PYTHONUTF8": "1", "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
    env.pop("PYTEST_PLUGINS", None)
    result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True,
                            encoding="utf-8", timeout=45)
    assert result.returncode == int(fail), result.stdout + result.stderr
    assert config_file.read_text(encoding="utf-8") == config_text
    assert (tmp_path / "body.txt").read_text(encoding="utf-8") == "executed"
    assert (tmp_path / "finally.txt").read_text(encoding="utf-8") == "finished"
    history = json.loads((tmp_path / "events.json").read_text(encoding="utf-8"))
    events = history["events"]
    count = yaml_rounds or 1
    if mode == "debug":
        count = 1 if fail else rounds or 1
    assert events.count("device_click") == count
    assert events.count("device_closed") == 1
    assert "external_io" not in events
    sessions = list((tmp_path / "outputs").rglob("session_result.json"))
    assert len(sessions) == 1
    session = json.loads(sessions[0].read_text(encoding="utf-8"))
    assert session["exitstatus"] == int(fail)
    assert session["stopped_at"] >= session["started_at"]
    cases = [case for round_ in session["rounds"] for case in round_["cases"]]
    assert [r["round"] for r in session["rounds"]] == list(range(1, count + 1))
    assert len(cases) == count
    for actual in cases:
        assert actual["outcome"] == ("failed" if fail else "passed")
        assert actual["extensions"]["dynamic_model"]["action_stats"] == {"click": 1}
        if mode in ("debug", "yaml_disabled", "status_only"):
            assert actual["extensions"]["dynamic_model"]["capture"] == {"logs": [], "traces": [], "errors": []}
    case = cases[0]
    assert [step["description"] for step in case["steps"]] == (
        ["inside collect"] if fail else ["inside collect", "after collect"]
    )
    if fail:
        assert case["failure"]["phase"] == "call"
        assert case["failure"]["type"] == "RuntimeError"
        assert "business failure inside collect" in case["failure"]["message"]
        assert "business failure inside collect" in case["longrepr"]
        scene = case["extensions"]["dynamic_model"]["failure_scene"]
        assert scene["activity"] == "offline.Main"
        assert (sessions[0].parent / scene["screenshot"]).is_file()
    else:
        assert case["failure"] is None
    if mode not in ("status_only", "upload"):
        _check_local_writes(history, session)
    return session, case, events


def _check_local_writes(history, session):
    """Check the durable milestones without assuming when a parser thread finishes."""
    dynamic = session["extensions"]["dynamic_model"]
    capture = dynamic["capture_enabled"]
    analysis = dynamic["analysis_enabled"]
    writes = history["session_writes"]
    events = history["events"]
    commit = "session_result.json"
    milestones = [e for e in events if e in {commit, "case_stop", "trace_ack", "round_stop"}]
    per_round = ["case_stop", commit, "trace_ack", commit, "round_stop", commit] if capture else [commit]
    # One case per round, plus initialization, runtime metadata, finish and processing summary.
    assert milestones == [commit] * 2 + per_round * len(session["rounds"]) + [commit] * 2
    assert writes[0]["rounds"] == []
    assert writes[1]["extensions"]["dynamic_model"]["local_run_id"] == dynamic["local_run_id"]
    assert writes[-2]["exitstatus"] == session["exitstatus"]
    assert writes[-1] == session
    assert events.count("parsed_results.json") == (1 + 2 * len(session["rounds"]) if analysis else 0)
    checkpoints = iter(writes[2:-2])
    for i, group in enumerate(session["rounds"]):
        final = group["cases"][0]
        if capture:
            pending = next(checkpoints)["rounds"][i]["cases"][0]
            assert pending["outcome"] == "pending"
            ext = pending["extensions"]["dynamic_model"]
            assert ext["action_stats"] == {"click": 1}
            assert ext.get("failure_scene") == final["extensions"]["dynamic_model"].get("failure_scene")
            assert ext["capture"]["logs"] == ext["capture"]["errors"] == []
            assert ext["capture"]["traces"][0]["name"] == "AppClick1.pftrace"
            assert ext["analysis"]["status"] == ("pending" if analysis else "disabled")
        teardown = next(checkpoints)["rounds"][i]["cases"][0]
        assert teardown["outcome"] == final["outcome"]
        saved = teardown["extensions"]["dynamic_model"]
        assert saved["action_stats"] == {"click": 1}
        assert bool(saved["capture"]["traces"]) is capture
        if capture:
            round_end = next(checkpoints)["rounds"][i]["extensions"]["dynamic_model"]
            assert round_end["capture"] == {"logs": [], "traces": [], "errors": []}
            assert round_end["analysis"]["status"] == ("pending" if analysis else "disabled")


@pytest.mark.parametrize("fail", [False, True], ids=["passes", "business_failure"])
def test_local_analysis_commits_case_and_round_results(tmp_path, fail):
    session, _, _ = _run(tmp_path, mode="analysis", fail=fail, yaml_rounds=2)
    parsed = json.loads((Path(session["output_dir"]) / "parsed_results.json").read_text(encoding="utf-8"))
    dynamic = session["extensions"]["dynamic_model"]
    assert parsed["local_run_id"] == dynamic["local_run_id"]
    assert dynamic["processing"]["analysis"] == {"completed": 4}
    by_round = {r["round"]: r for r in parsed["rounds"]}
    assert set(by_round) == {1, 2}
    for group in session["rounds"]:
        case = group["cases"][0]
        for result in (case, group):
            assert result["extensions"]["dynamic_model"]["analysis"]["status"] == "completed"
        detail = by_round[group["round"]]
        [sample] = detail["cases"]
        assert sample["case_id"] == case["case_id"]
        assert detail["round_logs"] == sample["log_results"] == sample["trace_results"] == [{"success": True}]


@pytest.mark.parametrize("mode, rounds", [
    ("yaml_disabled", None), ("debug", None), ("debug", 1), ("debug", 3),
])
@pytest.mark.parametrize("fail", [False, True], ids=["passes", "failure_propagates"])
def test_capture_disabled_preserves_case_execution(tmp_path, mode, rounds, fail):
    session, case, events = _run(tmp_path, mode=mode, fail=fail, rounds=rounds)
    # The skill reads only the requested case and round, including on a failed replay.
    report = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                                ".agents/skills/generate-case/scripts/case_result.py"))
    number = session["rounds"][-1]["round"]
    [(selected, node)] = report["select"](session, case["nodeid"], number)
    summary = report["summarize"](session, selected, node, Path(session["output_dir"]) / "session_result.json")
    assert summary["round"] == number and summary["action_stats"] == {"click": 1}
    assert summary["capture_enabled"] is False and summary["capture_errors"] == []
    dynamic = session["extensions"]["dynamic_model"]
    for flag in ("capture_enabled", "analysis_enabled", "upload_enabled"):
        assert dynamic[flag] is False
    assert case["extensions"]["dynamic_model"]["capture"] == {"logs": [], "traces": [], "errors": []}
    assert not list(tmp_path.rglob("traces"))
    assert not list(tmp_path.rglob("parsed_results.json"))
    assert not set(events).intersection({
        "capture_init", "case_start", "case_stop", "round_start", "round_stop",
        "trace_start", "trace_stop", "trace_ack", "device_time",
        "analysis_init", "analysis_parse", "upload_start", "upload_session",
    }), events


def test_capture_off_allows_explicit_execution_status_upload(tmp_path):
    session, case, events = _run(tmp_path, mode="status_only", yaml_rounds=2)
    dynamic = session["extensions"]["dynamic_model"]
    assert dynamic["capture_enabled"] is dynamic["analysis_enabled"] is False
    assert dynamic["upload_enabled"] is True
    assert case["extensions"]["dynamic_model"]["capture"] == {"logs": [], "traces": [], "errors": []}
    assert "upload_start" in events and "upload_session" in events
    assert "device_status=completed" in events
    assert events.count("upload_case") == events.count("upload_capture=disabled") == 2
    assert dynamic["processing"]["report"]["status"] == "completed"
    assert not {"capture_init", "device_time", "analysis_init", "round_start", "trace_start"}.intersection(events)


@pytest.mark.parametrize("yaml_rounds", [None, 1], ids=["omitted", "explicit_one"])
def test_single_round_upload_includes_round_analysis(tmp_path, yaml_rounds):
    session, _, events = _run(tmp_path, mode="upload", yaml_rounds=yaml_rounds)
    assert events.count("round_start") == events.count("round_stop") == 1
    assert events.count("analysis_parse") == 2
    assert events.count("upload_case") == events.count("upload_round") == 1
    assert events.count("upload_session") == 1
    assert "device_status=completed" in events
    assert r"result_dir=\\nas\reports\capture-smoke" in events
    assert session["extensions"]["dynamic_model"]["processing"]["report"]["status"] == "completed"


def test_capture_defaults_to_enabled(tmp_path):
    session, case, events = _run(tmp_path, mode="default")
    assert session["extensions"]["dynamic_model"]["capture_enabled"] is True
    assert not case["extensions"]["dynamic_model"]["capture"]["errors"]
    for event in ("capture_init", "round_start", "round_stop", "case_start", "case_stop",
                  "trace_start", "trace_stop", "device_time"):
        assert events.count(event) == 1, events
    assert not set(events).intersection({"analysis_init", "analysis_parse", "upload_start", "upload_session"})


def _round_config(tmp_path, *, debug, rounds, yaml_rounds=None, dynamic=True, repeat=False):
    """Resolve scheduling policy without constructing a device or starting pytest."""
    from exfw.models.dynamic.dynamic_pytest.plugin import _build_dynamic_run_config
    from exfw.pytest_framework.plugin import _build_run_config

    project = {
        "execution": {"name": "round-policy", "output_dir": "outputs"},
        "testbeds": {"offline": {"devices": [
            {"name": "main", "serial": "OFFLINE-ROUND-POLICY", "driver": "adb"},
        ]}},
    }
    if yaml_rounds is not None:
        project["execution"]["rounds"] = yaml_rounds
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(project), encoding="utf-8")
    options = {"--project-config": str(path), "--task-id": None,
               "--testbed": "offline", "--exfw-rounds": rounds}
    config = SimpleNamespace(
        getoption=options.__getitem__, rootpath=tmp_path,
        stash={},
        pluginmanager=SimpleNamespace(hasplugin=lambda name: debug),
    )
    item = SimpleNamespace(get_closest_marker=lambda name: object() if repeat else None)
    session = Mock(spec=pytest.Session, config=config, items=[item])
    if dynamic:
        run, _, _ = _build_dynamic_run_config(session)
        return run
    return _build_run_config(session)


@pytest.mark.parametrize("debug, dynamic, rounds, yaml_rounds, expected", [
    (True, True, None, None, 1),
    (True, True, None, 1, 1),
    (True, True, None, 2, 1),
    (True, True, 1, 2, 1),
    (True, True, 3, 2, 3),
    (False, True, None, 2, 2),
    (False, True, None, None, 1),
    (False, True, None, 1, 1),
    (False, False, None, 2, None),
    (True, False, None, 2, None),
    (True, False, 1, 2, 1),
    (True, False, 3, 2, 3),
])
def test_round_policy(tmp_path, debug, dynamic, rounds, yaml_rounds, expected):
    run = _round_config(tmp_path, debug=debug, dynamic=dynamic,
                        rounds=rounds, yaml_rounds=yaml_rounds)
    assert run.rounds == expected


@pytest.mark.parametrize("debug, rounds, repeat, message", [
    (False, 3, False, "--exfw-rounds"),
    (False, None, True, "exfw_repeat"),
    (True, 3, True, "exfw_repeat"),
    (True, 0, False, "正整数"),
    (True, -1, False, "正整数"),
])
def test_invalid_dynamic_round_policy(tmp_path, debug, rounds, repeat, message):
    with pytest.raises(ValueError, match=message):
        _round_config(tmp_path, debug=debug, rounds=rounds, yaml_rounds=2, repeat=repeat)
