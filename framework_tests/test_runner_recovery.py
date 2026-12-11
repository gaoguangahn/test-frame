"""验证任务中断后的结果可读取以及报告对部分数据的处理。"""
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

from exfw.models.dynamic.runner.config import load_dynamic_runner_plan, DynamicRunnerConfig, DynamicRunnerTask
from exfw.models.dynamic.report.data.report_dataset import build_report_dataset


def test_output_directory_has_name_and_timestamp(tmp_path, monkeypatch):
    config = tmp_path / 'project.yaml'
    config.write_text('''test_models:
  dynamic_model:
    runner:
      output_dir: outputs
      name: debug
      case_dir: tests
testbeds:
  lab:
    devices: [{name: main, serial: SN, driver: adb}]
''', encoding='utf-8')
    monkeypatch.setattr("exfw.models.dynamic.runner.batch.read_main_build", lambda _: ("BVL-AN00", "1.0(C00)"))
    (tmp_path / "tests").mkdir()
    plan, tasks = load_dynamic_runner_plan(config)
    assert plan.case_dir == tmp_path / "tests"
    assert plan.output_dir.parent == tmp_path / 'outputs' / 'BVL-AN00'
    assert plan.output_dir.name.startswith('debug_')
    assert len(plan.output_dir.name) == len('debug_20261104_123456')
    assert tasks[0].output_dir == plan.output_dir / 'lab'
    assert tasks[0].main_serial == 'SN'


@pytest.mark.parametrize("second", [("BVL", "V2"), ("OTHER", "V1")])
def test_runner_rejects_mixed_builds_before_creating_batch(tmp_path, monkeypatch, capsys, second):
    from exfw.models.dynamic.runner.main import main
    project = tmp_path / "project.yaml"
    project.write_text("""test_models: {dynamic_model: {runner: {case_dir: .}}}
testbeds:
  first: {devices: [{name: main, serial: A, driver: adb}]}
  second: {devices: [{name: main, serial: B, driver: adb}]}
""", encoding="utf-8")
    builds = {"A": ("BVL", "V1"), "B": second}
    monkeypatch.setattr("exfw.models.dynamic.runner.batch.read_main_build", lambda spec: builds[spec.serial])
    assert main(["--project-config", str(project)]) == 2
    error = capsys.readouterr().err
    assert "first (A)" in error and "second (B)" in error
    assert not (tmp_path / "outputs").exists()


@pytest.mark.parametrize("second_model, second_version, parent", [
    ("BVL", "V2", "BVL"), ("OTHER", "V2", "mixed_models"), ("BVL", "", "BVL"),
])
def test_named_batch_keeps_device_builds(tmp_path, monkeypatch, second_model, second_version, parent):
    from exfw.models.dynamic.runner.result import TaskResultStore

    project = tmp_path / "project.yaml"
    project.write_text("""test_models: {dynamic_model: {runner: {name: shared, case_dir: .}}}
testbeds:
  first: {devices: [{name: main, serial: A, driver: adb, model: BVL}]}
  second: {devices: [{name: main, serial: B, driver: adb}]}
""", encoding="utf-8")
    props = {"A": {"getprop ro.build.display.id": "V1"},
             "B": {"getprop ro.product.model": second_model, "getprop ro.build.display.id": second_version}}
    monkeypatch.setattr("exfw.models.dynamic.runner.batch.adbutils.adb.device",
                        lambda serial: SimpleNamespace(shell=lambda cmd, timeout: props[serial][cmd]))
    plan, tasks = load_dynamic_runner_plan(project)
    assert plan.output_dir.parent == tmp_path / "outputs" / parent
    assert plan.output_dir.name.startswith("shared_")
    plan.output_dir.mkdir(parents=True)
    manifest = TaskResultStore(plan, tasks, 0).path
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["system_version"] is None
    assert [(task["output_dir"], task["model"], task["system_version"]) for task in data["tasks"]] == [
        ("first", "BVL", "V1"), ("second", second_model, second_version or None)]


@pytest.mark.parametrize("manual", [False, True], ids=["auto-report", "manual-report"])
def test_crashed_child_keeps_completed_data_and_partial_report(tmp_path, monkeypatch, manual):
    from exfw.models.dynamic.runner.main import main
    # 只替换 ADB 边界。runner、子进程退出、报告生成均走正常入口。
    props = {"getprop ro.product.model": "BVL-AN00", "getprop ro.build.display.id": "11.0.0.115(C00)"}
    device = SimpleNamespace(shell=lambda cmd, timeout: props[cmd])
    monkeypatch.setattr("exfw.models.dynamic.runner.batch.adbutils.adb.device", lambda serial: device)
    runner_options = "case_dir: ., generate_report: false" if manual else "case_dir: ."
    (tmp_path / 'project.yaml').write_text(f'''test_models:
  dynamic_model:
    runner: {{{runner_options}}}
testbeds:
  lab:
    devices: [{{name: main, serial: SN, driver: adb}}]
''', encoding='utf-8')
    (tmp_path / 'conftest.py').write_text('''
import pytest
from exfw.models.dynamic.result.parsed_store import ParsedResultStore
from exfw.pytest_framework.result.store import get_session_result_store
pytest_plugins = ["exfw.pytest_framework.plugin"]
@pytest.fixture(autouse=True)
def save_parsed(request, case_artifacts):
    yield
    if request.node.name == "test_a_completed":
        case_id, nodeid = case_artifacts.case_id, request.node.nodeid
        get_session_result_store(request.config).update_case_extension(
            1, case_id, nodeid, "dynamic_model", {"action_stats": {
                "start_app": 2, "start_pkg": 3, "home": 1, "open_control": 3,
                "open_notification": 1, "home_slide": 5, "home_search_slide": 2,
            }},
        )
        radar_records = [
            {"Type": kind, "Name": "activity", "Marks": [0, 50, 84, 134], "Counts": [100, 2, 0, 0]}
            for kind in ("HOME_TO_APP_ANIMATION", "APP_CONTROL_CENTER_PANEL", "APP_NOTIFICATION_PANEL",
                         "LAUNCHER_SLIDE_ANIMATION", "HIBOARD_SLIDE_IN", "PULL_TO_SEARCH_ANIMATION")
        ]
        store = ParsedResultStore(case_artifacts.root_dir, "test-run")
        store.update({"round": 1, "case_id": case_id, "nodeid": nodeid, "case": request.node.name}, [
            {"success": True, "data": {"parse_io_stat": {"R-sectors": 12345},
                                       "parse_animation_jank": {"time": 3600, "data": radar_records}}},
        ], [])
''', encoding='utf-8')
    (tmp_path / 'test_case.py').write_text('''
import os
def test_a_completed(): pass
def test_b_crash(): os._exit(7)
''', encoding='utf-8')
    assert main(["--project-config", str(tmp_path / "project.yaml")]) == 1
    root, = (tmp_path / "outputs" / "BVL-AN00").glob("11.0.0.115(C00)_*")
    batch = json.loads((root / "task_result.json").read_text(encoding="utf-8"))
    assert batch["system_version"] == "11.0.0.115(C00)"
    assert batch["case_dir"] == str(tmp_path)
    assert batch["tasks"][0]["exit_code"] == 7
    assert batch["tasks"][0]["status"] == "interrupted"
    assert batch["tasks"][0]["output_dir"] == "lab"
    session = json.loads((root / 'lab' / 'session_result.json').read_text(encoding='utf-8'))
    assert session['summary']['passed'] == 1 and session['stopped_at'] is None
    assert json.loads((root / 'lab' / 'parsed_results.json').read_text(encoding='utf-8'))['rounds']
    data = build_report_dataset(runner_output_dir=str(root), source='local', serial=['SN'])
    assert [item['case'] for item in data.case_results] == ['test_a_completed']
    output = root / "performance_report.xlsx"
    if manual:
        assert not output.exists()
        subprocess.run([
            sys.executable, "-X", "utf8", "-m", "exfw.models.dynamic.report",
            "--task-dir", str(root), "--output", str(output),
            "--source", "local", "--serial", "SN", "--round", "1",
        ], check=True, timeout=30)
    book = load_workbook(output, read_only=True)
    try:
        assert book.sheetnames[0] == "0.结果汇总"
        assert any(12345 in row for row in book["13.IOStat"].values)
        totals = {}
        jank_rates = {}
        scene = None
        for name, metric, _, value, *_ in book["0.结果汇总"].values:
            if name:
                scene = name
            if metric == "总动效次数":
                totals[scene] = value
            if isinstance(metric, str) and metric.startswith("总卡顿次数（>50ms）/"):
                jank_rates[(scene, metric.rsplit("/", 1)[-1])] = value
        assert totals == {
            "应用启动退出动效（性能雷达）": 6,
            "下拉通控动效（性能雷达）": 4,
            "桌面滑动（性能雷达）": 5,
            "负一屏动效（性能雷达）": 0,
            "下拉搜索动效（性能雷达）": 2,
        }
        assert jank_rates[("应用启动退出动效（性能雷达）", "百次启退")] == 33.33
        assert jank_rates[("下拉通控动效（性能雷达）", "百次动效")] == 100
        assert jank_rates[("负一屏动效（性能雷达）", "百次动效")] == "-"
        assert jank_rates[("负一屏动效（性能雷达）", "千小时")] == 2000
    finally:
        book.close()


def test_report_skips_missing_device_and_unmatched_data(tmp_path):
    (tmp_path / 'missing_session').mkdir()
    device = tmp_path / 'SN'
    device.mkdir()
    (device / 'session_result.json').write_text(json.dumps({'rounds': [{'round': 1, 'cases': [{'case_id': 'ok', 'nodeid': 'test_ok'}]}]}), encoding='utf-8')
    (device / 'parsed_results.json').write_text(json.dumps({'rounds': [{'round': 1, 'cases': [
        {'case_id': 'missing', 'nodeid': 'test_missing', 'case_name': 'test_missing'},
        {'case_id': 'ok', 'nodeid': 'test_ok', 'case_name': 'test_ok', 'log_results': [{'success': True}]}]}]}), encoding='utf-8')
    result = build_report_dataset(runner_output_dir=str(tmp_path), source='local')
    assert [case['case'] for case in result.case_results] == ['test_ok']


def test_report_cli_combines_independent_device_sessions_without_manifest(tmp_path):
    for serial, duration, total, passed in (("SN-A", 480, 2, 2), ("SN-B", 720, 4, 1)):
        device = tmp_path / serial
        device.mkdir()
        session = {
            "devices": [{"name": "main", "serial": serial}],
            "duration": duration, "summary": {"total": total, "passed": passed},
            "rounds": [{"round": 1, "cases": [{"case_id": "case", "nodeid": "test_case"}]}],
        }
        parsed = {"rounds": [{"round": 1, "cases": [{
            "case_id": "case", "nodeid": "test_case", "case_name": "test_case",
            "log_results": [{"success": True, "data": {"parse_io_stat": {"R-sectors": duration}}}],
        }]}]}
        (device / "session_result.json").write_text(json.dumps(session), encoding="utf-8")
        (device / "parsed_results.json").write_text(json.dumps(parsed), encoding="utf-8")

    output = tmp_path / "combined.xlsx"
    subprocess.run([
        sys.executable, "-X", "utf8", "-m", "exfw.models.dynamic.report",
        "--task-dir", str(tmp_path), "--output", str(output),
    ], check=True, timeout=30)
    book = load_workbook(output, read_only=True)
    try:
        header = book["0.结果汇总"]["A1"].value
        assert "设备数: 2" in header
        assert "总测试时间: 0小时12分钟0秒" in header
        assert "用例总数: 6" in header and "通过率: 50.0%" in header
        assert {row[0] for row in list(book["13.IOStat"].values)[1:]} == {"SN-A", "SN-B"}
    finally:
        book.close()


def test_runner_exception_persists_interrupted_status_and_logs(tmp_path, monkeypatch, capsys):
    import exfw.models.dynamic.runner.main as runner
    root = tmp_path / 'run'
    cfg = DynamicRunnerConfig(tmp_path / 'project.yaml', tmp_path, tmp_path / 'tests', root, 1)
    task = DynamicRunnerTask('lab', 'SN', root / 'SN')
    monkeypatch.setattr(runner, 'load_dynamic_runner_plan', lambda _: (cfg, [task]))
    def fail(**kwargs):
        kwargs['store'].update('SN', status='running')
        raise RuntimeError('runner test error')
    monkeypatch.setattr(runner, 'run_tasks', fail)
    assert runner.main(['--project-config', str(tmp_path / 'project.yaml')]) == 1
    data = json.loads((root / 'task_result.json').read_text(encoding='utf-8'))
    assert data['status'] == 'interrupted' and data['tasks'][0]['status'] == 'interrupted'
    assert 'runner test error' in (root / 'runner.log').read_text(encoding='utf-8')
    assert 'runner test error' in capsys.readouterr().err


def test_child_startup_error_writes_runner_diagnostics(tmp_path, monkeypatch, capsys):
    import exfw.models.dynamic.runner.main as runner

    project = tmp_path / "project.yaml"
    project.write_text("testbeds: []\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text('pytest_plugins = ["exfw.pytest_framework.plugin"]\n', encoding="utf-8")
    case = tmp_path / "test_case.py"
    case.write_text("def test_ok(): pass\n", encoding="utf-8")
    root = tmp_path / "run"
    config = DynamicRunnerConfig(project, tmp_path, tmp_path, root)
    task = DynamicRunnerTask("lab", "SN", root / "lab")
    monkeypatch.setattr(runner, "load_dynamic_runner_plan", lambda _: (config, [task]))

    assert runner.main(["--project-config", str(project)]) == 1
    assert "testbeds 必须是映射对象" in (root / "runner.log").read_text(encoding="utf-8")
    assert "runner.log" in capsys.readouterr().out
    assert not list(task.output_dir.glob("*.log"))


def test_existing_output_directory_is_not_overwritten(tmp_path, monkeypatch):
    import exfw.models.dynamic.runner.main as runner
    root = tmp_path / 'same_second'
    root.mkdir()
    marker = root / 'existing.txt'
    marker.write_text('keep', encoding='utf-8')
    cfg = DynamicRunnerConfig(tmp_path / 'project.yaml', tmp_path, tmp_path / 'tests', root)
    monkeypatch.setattr(runner, 'load_dynamic_runner_plan', lambda _: (cfg, [DynamicRunnerTask('lab', 'SN', root / 'SN')]))
    assert runner.main(['--project-config', str(tmp_path / 'project.yaml')]) == 2
    assert marker.read_text(encoding='utf-8') == 'keep'
