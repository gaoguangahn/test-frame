"""实际 pytest 子进程验证调试和 runner 配置边界。"""
import json
import os
from pathlib import Path
import subprocess
import sys


def make_project(root, beds='''  lab_a:
    devices: [{name: main, serial: SN_A, driver: adb}]
'''):
    (root / 'pyproject.toml').write_text('[tool.pytest.ini_options]\n', encoding='utf-8')
    (root / 'project.yaml').write_text('''execution: {output_dir: results, name: demo}
test_models:
  dynamic_model:
    upload: {enabled: false}
    runner: {case_dir: .}
testbeds:
''' + beds, encoding='utf-8')
    (root / 'conftest.py').write_text('''
from pathlib import Path
import pytest
from exfw.models.dynamic.capture.service import DynamicModelCaptureService
import exfw.models.dynamic.result.processor as processor
pytest_plugins = ["exfw.pytest_framework.plugin", "exfw.models.dynamic.dynamic_pytest.plugin"]
def upload(self, task_id):
    Path("server_called").write_text(task_id)
    return {"status": "completed", "task_id": task_id}
processor.DynamicResultProcessor.upload_session = upload
def before(self, **kwargs): Path("round_started").write_text("yes")
def after(self, **kwargs): pass
DynamicModelCaptureService.start_round_capture = before
DynamicModelCaptureService.stop_round_capture = after
@pytest.fixture(scope="session", autouse=True)
def dynamic_main_device_info(): pass
@pytest.fixture(autouse=True)
def dynamic_pre_case_recovery(): pass
@pytest.fixture(autouse=True)
def dynamic_case_capture(): pass
''', encoding='utf-8')
    (root / 'test_case.py').write_text('''
def test_config(run_config, pytestconfig):
    assert run_config.testbed_name in ("lab_a", "lab_b")
    assert run_config.device_specs[0].serial in ("SN_A", "SN_B")

def test_artifact(case_artifacts):
    path = case_artifacts.case_dir / "artifact.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("ok")
''', encoding='utf-8')


def options(root, *, upload=False, analysis=True, rounds=None, name="demo", parent="results"):
    import yaml
    path = root / "project.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf8"))
    data["execution"] = dict(name=name, output_dir=parent, rounds=rounds)
    model = data["test_models"]["dynamic_model"]
    model["analysis"] = dict(enabled=analysis)
    model["upload"] = dict(enabled=upload)
    path.write_text(yaml.safe_dump(data), encoding="utf8")


def run_pytest(root, *args, env=None):
    environ = dict(os.environ, PYTHONIOENCODING="utf-8")
    environ.pop('EXFW_RUNNER_MODE', None)
    if env:
        environ.update(env)
    return subprocess.run([sys.executable, '-m', 'pytest', str(root / 'test_case.py'), '-q', '-p', 'no:cacheprovider', *args], cwd=root, env=environ, text=True, encoding='utf-8', errors='replace', capture_output=True, timeout=30)


def test_default_debug_auto_device_offline_and_no_round(tmp_path):
    make_project(tmp_path)
    result = run_pytest(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    output = tmp_path / 'results' / 'demo' / 'lab_a'
    session = json.loads((output / 'session_result.json').read_text(encoding='utf-8'))
    assert session['testbed'] == 'lab_a'
    assert session['extensions']['dynamic_model']['analysis_enabled'] is True
    assert session['extensions']['dynamic_model']['upload_enabled'] is False
    assert not (tmp_path / 'server_called').exists()
    assert not (tmp_path / 'round_started').exists()
    assert str(output) in result.stdout
    assert (output / 'parsed_results.json').is_file()
    assert len(list(output.glob('round_001/*/artifact.txt'))) == 1
    assert not list(output.glob('test_*'))


def test_debug_explicit_rounds_and_output_parent(tmp_path):
    make_project(tmp_path)
    options(tmp_path, rounds=1, parent='custom')
    result = run_pytest(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / 'round_started').is_file()
    assert (tmp_path / 'custom' / 'demo' / 'lab_a' / 'session_result.json').is_file()


def test_multiple_beds_need_selection(tmp_path):
    make_project(tmp_path, '''  lab_a:
    devices: [{name: main, serial: SN_A, driver: adb}]
  lab_b:
    devices: [{name: main, serial: SN_B, driver: adb}]
''')
    missing = run_pytest(tmp_path)
    assert missing.returncode != 0 and '--testbed' in missing.stderr
    chosen = run_pytest(tmp_path, '--testbed', 'lab_b')
    assert chosen.returncode == 0, chosen.stdout + chosen.stderr
    session = json.loads((tmp_path / 'results' / 'demo' / 'lab_b' / 'session_result.json').read_text(encoding='utf-8'))
    assert session['testbed'] == 'lab_b'


def test_runner_child_uses_testbed_directory_and_configured_upload(tmp_path, monkeypatch):
    from exfw.models.dynamic.runner.config import load_dynamic_runner_plan
    from exfw.models.dynamic.runner.main import build_pytest_command

    make_project(tmp_path)
    monkeypatch.setattr("exfw.models.dynamic.runner.batch.read_main_build", lambda _: ("Model", "Build"))
    options(tmp_path, upload=True, rounds=1)
    config, (task,) = load_dynamic_runner_plan(tmp_path / "project.yaml")
    command = build_pytest_command(runner_config=config, task=task)
    assert command[command.index("--task-id") + 1] == config.task_id
    env = dict(os.environ, EXFW_RUNNER_MODE="1")
    result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=30)
    device_dir = task.output_dir
    assert result.returncode == 0, result.stdout + result.stderr
    data = json.loads((device_dir / 'session_result.json').read_text(encoding='utf-8'))
    assert data['extensions']['dynamic_model']['upload_enabled'] is True
    assert data['extensions']['dynamic_model']['task_id'] == config.task_id
    assert (tmp_path / 'server_called').read_text() == config.task_id
    assert not (device_dir / 'lab_a').exists()


def test_direct_pytest_can_enable_upload(tmp_path):
    make_project(tmp_path)
    options(tmp_path, upload=True)
    result = run_pytest(tmp_path, "--task-id", "10086")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "server_called").read_text() == "10086"


def test_disable_analysis_keeps_round_capture_with_optional_upload(tmp_path):
    make_project(tmp_path)
    options(tmp_path, analysis=False, upload=True, name="capture-only", rounds=1)
    result = run_pytest(tmp_path, "--task-id", "capture-only")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "server_called").read_text() == "capture-only"
    assert not (tmp_path / "results/capture-only/lab_a/parsed_results.json").exists()

    options(tmp_path, analysis=False, rounds=1)
    result = run_pytest(tmp_path, "--task-id", "offline")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "round_started").is_file()
    output = tmp_path / "results" / "demo" / "lab_a"
    session = json.loads((output / "session_result.json").read_text(encoding="utf-8"))
    dynamic = session["extensions"]["dynamic_model"]
    assert dynamic["task_id"] == "offline"
    assert dynamic["analysis_enabled"] is False and dynamic["upload_enabled"] is False
    assert dynamic["processing"]["analysis"] == {"disabled": 1}
    assert dynamic["processing"]["upload"] == {"disabled": 1}
    assert not (output / "parsed_results.json").exists()


def test_generic_pytest_does_not_autoselect_device(tmp_path):
    make_project(tmp_path)
    (tmp_path / 'conftest.py').write_text('pytest_plugins = ["exfw.pytest_framework.plugin"]\n', encoding='utf-8')
    (tmp_path / 'test_case.py').write_text('def test_plain(run_config):\n    assert run_config.testbed_name is None\n    assert not run_config.device_specs\n', encoding='utf-8')
    result = run_pytest(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / 'results' / 'demo' / 'session_result.json').is_file()


def test_named_directory_rejects_duplicate_without_deleting_user_files(tmp_path):
    make_project(tmp_path)
    target = tmp_path / 'results' / 'demo' / 'lab_a'
    target.mkdir(parents=True)
    marker = target / 'previous.trace'
    marker.write_text('keep', encoding='utf-8')
    result = run_pytest(tmp_path)
    assert result.returncode != 0 and 'execution.name' in result.stderr
    assert marker.read_text(encoding='utf-8') == 'keep'


def test_offline_role_only_fails_when_used(tmp_path):
    make_project(tmp_path, '''  lab_a:
    devices: [{name: assistant, serial: SN_OFF, driver: adb}, {name: main, serial: SN_OK, driver: adb}]
''')
    (tmp_path / 'conftest.py').write_text('''
from types import SimpleNamespace
from exfw.pytest_framework.core.device_session import DeviceSession
pytest_plugins = ["exfw.pytest_framework.plugin"]

def connect(self, *, name, serial, **kwargs):
    if name == "assistant":
        raise ConnectionError("offline")
    return SimpleNamespace(serial=serial)

DeviceSession.connect = connect
''', encoding='utf-8')
    (tmp_path / 'test_case.py').write_text('''
from exfw.models.generic import GenericCase

class TestDevice(GenericCase):
    def test_online(self):
        assert "assistant" in self.devices
        assert self.device.serial == "SN_OK"

    def test_offline(self):
        self.devices["assistant"]

    def test_after_failure(self):
        assert self.devices["main"].serial == "SN_OK"
''', encoding='utf-8')
    result = run_pytest(tmp_path, '--testbed', 'lab_a')
    assert result.returncode == 1, result.stdout + result.stderr
    assert '[DEVICE_UNAVAILABLE]' in result.stdout and 'SN_OFF' in result.stdout
    session = json.loads((tmp_path / 'results' / 'demo' / 'lab_a' / 'session_result.json').read_text(encoding='utf-8'))
    assert [case['outcome'] for case in session['rounds'][0]['cases']] == ['passed', 'failed', 'passed']


def test_runner_uses_default_project_config_from_parent(tmp_path, monkeypatch):
    import exfw.models.dynamic.runner.main as runner
    make_project(tmp_path)
    child = tmp_path / 'nested'
    child.mkdir()
    monkeypatch.chdir(child)
    seen = []
    def fake_load(path):
        seen.append(Path(path))
        raise ValueError('stop before execution')
    monkeypatch.setattr(runner, 'load_dynamic_runner_plan', fake_load)
    assert runner.main([]) == 2
    assert seen == [tmp_path / 'project.yaml']


def test_collection_does_not_reserve_output_or_upload(tmp_path):
    make_project(tmp_path)
    options(tmp_path, upload=True, rounds=2)
    result = run_pytest(tmp_path, "--collect-only")
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / "results").exists()
    assert not (tmp_path / "server_called").exists()
    assert not (tmp_path / "round_started").exists()


def test_opt_in_debug_stops_before_recovery_and_reuses_scene(tmp_path):
    """通过真实 pytest 调度验证失败现场、清理顺序及重跑隔离。"""
    import cv2
    import numpy as np

    make_project(tmp_path)
    options(tmp_path, analysis=False, rounds=2)
    (tmp_path / "test_case.py").write_text("""
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from exfw.models.dynamic.base_case import DynamicCase

class Phone:
    serial = "SN_A"
    def top_activity(self):
        return "example.app", "ListActivity"
    def get_screen_size(self):
        return (10, 10)
    def dump_ui_hierarchy(self, *, compressed):
        assert not compressed
        return '<hierarchy><node text="list"><node password="true" text="secret" content-desc="secret" bounds="[1,1][4,4]"/></node></hierarchy>'
    def screenshot(self):
        with Path("shots").open("a") as stream:
            stream.write("s")
        return np.full((10, 10, 3), 255, dtype=np.uint8)

@pytest.fixture
def devices():
    yield {"main": Phone()}
    Path("closed").write_text("yes")

@pytest.fixture
def dynamic_capture_service():
    return SimpleNamespace(create_tracer=lambda **kw: None)

@pytest.fixture
def keyboard_factory():
    return None

class TestDebug(DynamicCase):
    def test_first(self):
        raise AssertionError("missing entry")

    def test_next(self):
        Path("next").touch()
""", encoding="utf8")
    for attempt in (1, 2):
        result = run_pytest(tmp_path, "-p", "exfw.debug.plugin")
        assert result.returncode == 1 and "missing entry" in result.stdout, result.stdout + result.stderr
        assert (tmp_path / "closed").exists() and not (tmp_path / "next").exists()
        assert (tmp_path / "shots").read_text() == "s" * attempt
    sessions = list((tmp_path / "results/debug_runs").glob("*/lab_a/session_result.json"))
    assert len(sessions) == 2
    for path in sessions:
        case, = json.loads(path.read_text(encoding="utf8"))["rounds"][0]["cases"]
        assert case["failure"]["phase"] == "call"
        folder = path.parent / case["artifacts"]["case_dir"] / "debug"
        scene = json.loads((folder / "scene.json").read_text(encoding="utf8"))
        assert scene["activity"] == "ListActivity"
        xml = (folder / "hierarchy.xml").read_text(encoding="utf8")
        assert "secret" not in xml and "list" in xml
        shot = path.parent / case["extensions"]["dynamic_model"]["failure_scene"]["screenshot"]
        assert shot == folder / "screenshot.png"
        image = cv2.imdecode(np.fromfile(shot, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert image[1, 1].max() == 0 and image[5, 5].min() == 255


def test_debug_setup_failure_does_not_hide_original_error(tmp_path):
    make_project(tmp_path)
    (tmp_path / "conftest.py").write_text('pytest_plugins = ["exfw.pytest_framework.plugin"]', encoding="utf8")
    (tmp_path / "test_case.py").write_text("""
import pytest

class Phone:
    def top_activity(self):
        return "example.app", "ListActivity"
    def dump_ui_hierarchy(self, *, compressed):
        return '<hierarchy><node text="hello"/></hierarchy>'
    def get_screen_size(self):
        return (10, 10)
    def screenshot(self):
        raise OSError("no screenshot")

@pytest.fixture
def devices():
    return {"main": Phone(), "secondary": Phone()}

@pytest.fixture
def broken(devices):
    raise RuntimeError("setup failed here")

def test_setup(broken):
    pass
""", encoding="utf8")
    for args in ((), ("-p", "exfw.debug.plugin")):
        result = run_pytest(tmp_path, *args)
        assert result.returncode == 1 and "setup failed here" in result.stdout, result.stdout + result.stderr
        scenes = list(tmp_path.rglob("scene.json"))
        assert len(scenes) == (2 if args else 0), result.stdout + result.stderr
        for path in scenes:
            scene = json.loads(path.read_text(encoding="utf8"))
            assert scene["errors"] == {"screenshot": "OSError"}
            assert scene["phase"] == "setup" and scene["hierarchy"] == "hierarchy.xml"
