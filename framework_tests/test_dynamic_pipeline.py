"""验证动态模型离线解析落盘和上传状态，不依赖设备或内网。"""
import json
import subprocess
import sys
from types import SimpleNamespace

from openpyxl import load_workbook

from exfw.models.dynamic.capture.profile import CaptureProfile, load_capture_profile
from exfw.models.dynamic.capture.service import DynamicModelCaptureService
from exfw.models.dynamic.analyse.profile import load_analysis_profile
from exfw.models.dynamic.result.processor import DynamicResultProcessor
from exfw.pytest_framework.result.store import SessionResultStore
from exfw.models.dynamic.report.data.local_results import load_local_results
from exfw.models.dynamic.report.data.data_models import DynamicReportTask
from exfw.models.dynamic.report.data.report_dataset import build_report_dataset
from exfw.models.dynamic.report.report_generate import ReportGenerator


def test_profiles_keep_existing_capture_and_parser_defaults():
    capture = load_capture_profile()
    assert capture.round_start == ("jank_log", "events_log", "adb_log", "dmesg_log")
    assert capture.case_start == ("io_stat", "proc_memory", "radar")
    analysis = load_analysis_profile()
    assert analysis.trace["AppLaunch"] == [{"metric": "startup_transition"}]
    assert "parse_fluency_fling_jank" in analysis.log["actionstats"]


def make_store(tmp_path):
    return SessionResultStore(SimpleNamespace(output_dir=tmp_path, testbed_name=None, config_path=tmp_path / "project.yaml", artifact_layout="plain", device_specs=()))


def test_proc_memory_saves_both_stages_and_reports_all_samples(tmp_path, monkeypatch):
    task_dir = tmp_path / "device"
    logs_dir = task_dir / "logs"
    logs_dir.mkdir(parents=True)
    legacy = logs_dir / "proc_memory.txt"
    legacy.write_text("MemAvailable: 9000 kB\n", encoding="utf-8")
    samples = iter(("MemAvailable: 1024 kB\n", "MemAvailable: 3072 kB\n"))
    device = SimpleNamespace(shell=lambda command, timeout: next(samples))
    monkeypatch.setattr("exfw.aw.logcat.base_collector.adbutils.adb.device", lambda serial: device)
    capture = DynamicModelCaptureService(profile=CaptureProfile((), (), ("proc_memory",), ("proc_memory",)))
    capture.start_case_capture(serial="SN", logs_dir=logs_dir)
    capture.stop_case_capture(serial="SN", logs_dir=logs_dir)
    assert {path.name for path in logs_dir.iterdir()} == {"proc_memory_start.txt", "proc_memory_end.txt"}
    assert "1024" in (logs_dir / "proc_memory_start.txt").read_text(encoding="utf-8")
    assert "3072" in (logs_dir / "proc_memory_end.txt").read_text(encoding="utf-8")

    case_context = {"round": 1, "case_id": "demo", "nodeid": "test_demo", "case": "test_demo"}
    processor = DynamicResultProcessor(task_dir, make_store(task_dir))
    try:
        processor.submit_case_result(case_context, log_path=logs_dir, trace_path=None)
    finally:
        processor.shutdown()
    parsed = json.loads((task_dir / "parsed_results.json").read_text(encoding="utf-8"))
    entries = parsed["rounds"][0]["cases"][0]["log_results"]
    assert {entry["stage"]: entry["data"]["parse_proc_memory"]["/proc/meminfo.MemAvailable"] for entry in entries} == {
        "start": 1024, "end": 3072,
    }

    report = ReportGenerator()
    report.load_report_data(str(tmp_path), source="local")
    output = tmp_path / "report.xlsx"
    report.generate_report(output)
    book = load_workbook(output, read_only=True)
    try:
        rows = list(book["10.内存数据"].values)
        assert rows[0][:4] == ("sn", "loop", "case", "stage")
        assert [row[2:4] for row in rows[2:]] == [("test_demo", "start"), ("test_demo", "end")]
        assert any(row[1:4] == ("MemAvailable 均值", "-", 2) for row in book["0.结果汇总"].values)
    finally:
        book.close()


def test_offline_analysis_saved_without_creating_uploader(tmp_path):
    store = make_store(tmp_path)
    reporter = DynamicResultProcessor(tmp_path, store, upload_enabled=False, local_run_id="offline-1")
    reporter._analysis.parse = lambda *args: ([{"success": True, "data": {"metric": 1}}], [])
    reporter.submit_case_result({"task_id": None, "round": 1, "case": "test_a", "case_id": "a", "nodeid": "test_a"}, log_path=tmp_path / "logs", trace_path=tmp_path / "traces")
    reporter.shutdown()
    result = json.loads((tmp_path / "parsed_results.json").read_text(encoding="utf-8"))
    status = json.loads((tmp_path / "session_result.json").read_text(encoding="utf-8"))["rounds"][0]["cases"][0]["extensions"]["dynamic_model"]
    assert result["local_run_id"] == "offline-1"
    assert result["rounds"][0]["cases"][0]["log_results"][0]["success"] is True
    assert status["analysis"]["status"] == "completed"
    assert status["upload"]["status"] == "disabled"
    assert reporter.summary()["upload"] == {"disabled": 1}


def test_upload_failure_recorded_without_losing_local_result(tmp_path, monkeypatch):
    store = make_store(tmp_path)
    reporter = DynamicResultProcessor(tmp_path, store, upload_enabled=True)
    reporter._analysis.parse = lambda *args: ([{"success": False, "error": "parse failed"}], [{"success": True}])
    store.update_extension("dynamic_model", {"local_run_id": reporter.local_run_id})
    (tmp_path / "main_device_info.json").write_text(json.dumps(dict(model="M", serial="SN", detail={})))

    def offline(*args):
        assert (tmp_path / "parsed_results.json").is_file()
        raise TimeoutError("offline")

    monkeypatch.setattr("exfw.models.dynamic.upload.service.ReportClient.put", offline)
    reporter.submit_case_result({"task_id": "server-id", "round": 1, "case": "test_b", "case_id": "b", "nodeid": "test_b"}, log_path=tmp_path / "logs", trace_path=None)
    reporter.shutdown()
    store.finish(0)
    assert reporter.upload_session("server-id")["status"] == "failed"
    status = json.loads((tmp_path / "session_result.json").read_text(encoding="utf-8"))["rounds"][0]["cases"][0]["extensions"]["dynamic_model"]
    assert status["analysis"]["status"] == "partial"
    assert status["upload"]["status"] == "failed"
    assert "offline" in status["upload"]["error"]


def test_local_report_loads_only_selected_round_without_server_id(tmp_path):
    parsed = {"rounds": [{"round": r, "round_logs": [{"success": True}], "cases": [{"case_id": "a", "nodeid": "test_a", "case_name": "test_a", "log_results": [], "trace_results": []}]} for r in (1, 2)]}
    (tmp_path / "parsed_results.json").write_text(json.dumps(parsed), encoding="utf-8")
    session = {"artifact_layout": "round", "rounds": [{"round": r, "cases": [{"case_id": "a", "nodeid": "test_a", "artifacts": {"case_dir": f"round_{r:03d}/test_a"}}]} for r in (1, 2)]}
    task = DynamicReportTask(tmp_path, None, "SN", session, {})
    results = load_local_results(task, 2)
    assert {item["case"] for item in results} == {"test_a", "__round_logs__"}
    assert {item["round"] for item in results} == {2}


def test_pytest_session_waits_for_offline_result_before_summary(tmp_path):
    (tmp_path / "project.yaml").write_text("test_models:\n  dynamic_model:\n    upload:\n      enabled: false\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text('''
import pytest
pytest_plugins = ["exfw.pytest_framework.plugin", "exfw.models.dynamic.dynamic_pytest.plugin"]
@pytest.fixture(scope="session", autouse=True)
def dynamic_main_device_info(): pass
@pytest.fixture(autouse=True)
def dynamic_pre_case_recovery(): pass
@pytest.fixture(autouse=True)
def dynamic_case_capture(request, case_artifacts, dynamic_case_result_reporter):
    yield
    dynamic_case_result_reporter._analysis.parse = lambda *args: ([{"success": True, "data": {}}], [])
    dynamic_case_result_reporter.submit_case_result(
        {"task_id": None, "serial": "fake", "round": 1, "case": "test_ok", "case_id": case_artifacts.case_id, "nodeid": request.node.nodeid},
        log_path=case_artifacts.case_dir / "logs", trace_path=None,
    )
''', encoding="utf-8")
    (tmp_path / "test_case.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    output = tmp_path / "outputs"
    process = subprocess.run([sys.executable, "-m", "pytest", str(tmp_path / "test_case.py"), "-q", "-p", "no:cacheprovider", "--project-config", str(tmp_path / "project.yaml")], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert process.returncode == 0, process.stdout + process.stderr
    session = json.loads((output / "session_result.json").read_text(encoding="utf-8"))
    dynamic = session["extensions"]["dynamic_model"]
    assert dynamic["task_id"] and dynamic["local_run_id"]
    assert dynamic["processing"]["analysis"] == {"completed": 1}
    assert dynamic["processing"]["upload"] == {"disabled": 1}
    assert (output / "parsed_results.json").is_file()
    assert session["rounds"][0]["cases"][0]["extensions"]["dynamic_model"]["analysis"]["status"] == "completed"
    dataset = build_report_dataset(runner_output_dir=str(tmp_path), source="local")
    assert len(dataset.case_results) == 1
    assert dataset.case_results[0]["case"] == "test_ok"
    reporter = ReportGenerator()
    reporter.load_report_data(str(tmp_path), source="local")
    reporter.generate_report(tmp_path / "report.xlsx")
    assert (tmp_path / "report.xlsx").is_file()


def test_common_base_does_not_initialize_capture_without_use(tmp_path):
    (tmp_path / "project.yaml").write_text("{}\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text('pytest_plugins = ["exfw.pytest_framework.plugin"]\n', encoding="utf-8")
    (tmp_path / "test_base.py").write_text('''
from exfw.pytest_framework import BaseTestCase
class TestPlain(BaseTestCase):
    def test_no_capture(self, pytestconfig):
        assert not hasattr(self, "logcat_manager")
        assert not hasattr(self, "trace_collector")
        assert not pytestconfig.pluginmanager.hasplugin("exfw.pytest_framework.fixtures.capture")
''', encoding="utf-8")
    process = subprocess.run([sys.executable, "-m", "pytest", str(tmp_path / "test_base.py"), "-q", "-p", "no:cacheprovider", "--project-config", str(tmp_path / "project.yaml")], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert process.returncode == 0, process.stdout + process.stderr


def test_dynamic_case_injects_model_owned_shared_tracer(tmp_path):
    (tmp_path / "project.yaml").write_text("test_models:\n  dynamic_model:\n    upload:\n      enabled: false\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text('''
from types import SimpleNamespace
import pytest
pytest_plugins = ["exfw.pytest_framework.plugin", "exfw.models.dynamic.dynamic_pytest.plugin"]
@pytest.fixture(scope="session")
def devices(): return {"main": SimpleNamespace(serial="fake", model="fake")}
@pytest.fixture(scope="session", autouse=True)
def dynamic_main_device_info(): pass
@pytest.fixture(autouse=True)
def dynamic_case_capture(): pass
''', encoding="utf-8")
    (tmp_path / "test_case.py").write_text('''
from exfw.models.dynamic import DynamicCase
class TestDynamic(DynamicCase):
    def test_tracer(self, dynamic_capture_service):
        assert self.tracer._collector is dynamic_capture_service._trace_collector
        assert self.tracer.build_trace_name("AppSwipe1") == "tracer_loop1_AppSwipe1"
''', encoding="utf-8")
    process = subprocess.run([sys.executable, "-m", "pytest", str(tmp_path / "test_case.py"), "-q", "-p", "no:cacheprovider", "--project-config", str(tmp_path / "project.yaml")], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert process.returncode == 0, process.stdout + process.stderr

def test_v3_device_upload_uses_final_outcome_and_scene(tmp_path, monkeypatch):
    """解析先完成时，上传仍使用最终的执行状态和动作次数。"""
    store = make_store(tmp_path)
    reporter = DynamicResultProcessor(tmp_path, store, upload_enabled=True)
    store.update_extension("dynamic_model", {"local_run_id": reporter.local_run_id})
    (tmp_path / "main_device_info.json").write_text(json.dumps(dict(model="M", serial="SN", detail={})))
    from threading import Event
    calls = []
    sent = Event()
    round_failed = Event()

    def put(client, path, body):
        if path.endswith("/logs") and not round_failed.is_set():
            round_failed.set()
            raise TimeoutError("模拟首次上传失败")
        calls.append((path, body))
        if "/cases/" in path:
            sent.set()
        return {"id": 10}

    monkeypatch.setattr("exfw.models.dynamic.upload.service.ReportClient.put", put)
    reporter._analysis.parse = lambda log, trace, brand: ([], [{"trace_name": "a", "success": True}] if trace else [])
    reporter.start_upload("batch")
    parsed = reporter.submit_case_result(dict(round=1, case="test_a", case_id="a", nodeid="test_a"),
                                log_path=None, trace_path="a", trace_scenes={"a": "打开会话"})
    reporter.submit_case_result(dict(round=1, case="__round_logs__"), log_path=None, trace_path=None)
    parsed.result(timeout=5)
    assert round_failed.wait(5)
    assert not sent.is_set()
    case = store.data.rounds[0].cases[0]
    case.outcome = "failed"
    case.extensions["dynamic_model"]["action_stats"] = {"click": 2}
    reporter.case_finished(1, "a")
    assert sent.wait(5)
    reporter.shutdown()
    store.finish(1)
    assert reporter.upload_session("batch")["status"] == "completed"
    assert [path for path, _ in calls] == [
        "/tasks/batch", "/tasks/batch/devices/SN", "/devices/10/rounds/1/cases/test_a",
        "/devices/10/rounds/1/logs", "/devices/10/completion"]
    body = calls[2][1]
    assert body["status"] == "failed" and body["action_stats"]["click"] == 2
    assert body["trace_result"][0]["scene"] == "打开会话" and body["traces"] == []
    assert calls[-1][1]["case_passed"] == 0


def test_report_directory(tmp_path):
    import pytest
    from exfw.models.dynamic.upload.paths import report_directory
    from exfw.project_config import resolve_task_dir

    for output in ("outputs", str(tmp_path / "other" / "BVL")):
        project = {"execution": {"output_dir": output, "name": "任务"}}
        task = resolve_task_dir(tmp_path, project)
        assert report_directory(task, project, tmp_path) == str(task.resolve())
        project["execution"]["remote_output_dir"] = r"\\10.163.5.3\outputs"
        assert report_directory(task, project, tmp_path) == r"\\10.163.5.3\outputs\任务"
        debug = task.parent / "debug_runs" / "abc"
        assert report_directory(debug, project, tmp_path) == r"\\10.163.5.3\outputs\debug_runs\abc"

    project["execution"]["remote_output_dir"] = "relative"
    with pytest.raises(ValueError, match="remote_output_dir"):
        report_directory(task, project, tmp_path)


def test_upload_without_analysis_and_parser_failure(tmp_path, monkeypatch):
    from threading import Event
    from exfw.pytest_framework.result.models import CaseResult

    for enabled in (False, True):
        folder = tmp_path / str(enabled)
        folder.mkdir()
        store = make_store(folder)
        store.data.testbed = "lab_a"
        client = DynamicResultProcessor(folder, store, analysis_enabled=enabled, upload_enabled=True,
                                        result_dir=r"\\server\outputs\demo", finish_task=True)
        store.update_extension("dynamic_model", {"local_run_id": client.local_run_id})
        (folder / "main_device_info.json").write_text(json.dumps(dict(model="M", serial="SN", detail={})))
        sent = Event()
        calls = {}

        def put(self, path, body):
            calls[path] = body
            if "/cases/" in path:
                sent.set()
            return {"id": 1, "report_id": 10}

        monkeypatch.setattr("exfw.models.dynamic.upload.service.ReportClient.put", put)
        client.start_upload("demo")
        if enabled:
            def fail(*args):
                raise ValueError("解析库异常")
            client._analysis.parse = fail
        ctx = dict(round=1, case="test_camera", case_id="test_camera__abcd", nodeid="test_camera")
        store.update_case_extension(1, ctx["case_id"], ctx["nodeid"], "dynamic_model", {
            "traces": [dict(name="a.pftrace", description="相机启动", available=True)],
            "logs": [dict(name="io_stat", path="logs/io_start.txt", status="completed", stage="start")],
        })
        client.submit_case_result(ctx, log_path=None, trace_path=None, capture_status={"status": "completed"})
        assert not sent.is_set()
        store.set_case(1, CaseResult(nodeid="test_camera", case_name="test_camera", case_id=ctx["case_id"],
                                    outcome="failed", failure={"message": "控件不存在"}))
        client.case_finished(1, ctx["case_id"])
        assert sent.wait(5)
        client.submit_case_result(dict(round=1, case="__round_logs__"), log_path=None, trace_path=None,
                                  capture_status={"status": "completed", "items": [
                                      dict(name="adb", path="round_001/logs/adb.log", status="completed")]})
        client.shutdown()
        store.finish(1)
        result = client.upload_session("demo")
        assert result["status"] == ("partial" if enabled else "completed")
        assert calls["/tasks/demo"]["result_dir"] == r"\\server\outputs\demo"
        assert calls["/tasks/demo/devices/SN"]["testbed"] == "lab_a"
        assert calls["/tasks/demo/devices/SN"]["analysis_enabled"] == enabled
        assert calls["/devices/1/rounds/1/logs"]["logs"][0]["name"] == "adb.log"
        body = calls["/devices/1/rounds/1/cases/test_camera"]
        assert body["case_id"] == ctx["case_id"] and body["failure"]["message"] == "控件不存在"
        assert body["analysis_status"] == ("failed" if enabled else "disabled")
        assert body["trace_result"] == body["log_result"] == []
        assert body["traces"][0]["scene"] == "相机启动"
        assert body["logs"][0]["name"] == "io_start.txt"
        assert (folder / "parsed_results.json").exists() == enabled
