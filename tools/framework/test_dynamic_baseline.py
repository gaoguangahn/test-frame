"""Offline dynamic baselines from docs/framework-review.md section 1.

Capture switches, debug and failure scenes are covered by the AW regressions.
These tests add suite ordering, physical layout and full-bed runner
coverage, reusing their simulated device/capture boundaries.
"""

import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest
import yaml


_ROOT = Path(__file__).resolve().parents[2]
_CAPTURE_CONFTEST = runpy.run_path(
    str(_ROOT / "tools/aw/test_dynamic_capture_modes.py")
)["_CONFTEST"]

_EXTRA_CONFTEST = '''
# Keep one simulated driver per session, with independent identities per bed.
_original_devices = devices.__wrapped__


@pytest.fixture(scope="session")
def devices(pytestconfig):
    for mapping in _original_devices():
        mapping["main"].serial = "OFFLINE-" + pytestconfig.getoption("testbed")
        yield mapping


@pytest.fixture(scope="module", autouse=True)
def module_lifetime():
    record("module_setup")
    yield
    record("module_teardown")


@pytest.fixture(scope="class", autouse=True)
def class_lifetime():
    record("class_setup")
    yield
    record("class_teardown")


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    name = config.getoption("testbed") + "-events.json"
    Path(__file__).with_name(name).write_text(json.dumps(events), encoding="utf-8")
'''

_CASES = '''
from conftest import record
from exfw.models.dynamic import DynamicCase


class TestBaseline(DynamicCase):
    def save(self, label):
        record("body_" + label)
        self.step(label, screenshot=False)
        paths = self.case_artifacts
        assert paths.root_dir.name in ("lab_a", "lab_b")
        assert paths.run_dir == paths.root_dir / f"round_{paths.round_no:03d}"
        assert paths.case_dir == paths.run_dir / paths.case_id
        for directory in ("logs", "pictures", "traces"):
            target = paths.case_dir / directory / "attachment.txt"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(label, encoding="utf-8")

    def test_a(self):
        self.save("A")
        self.device.click(point=(2, 3))
        self.device.swipe(start=(1, 1), end=(2, 2), times=2, interval=0)
        self.device.home_slide(start=(1, 1), end=(2, 2), times=3, interval=0)
        self.device.home()
        self.device.home(method="swipe")
        # Failed device actions must not count even when the case handles them.
        driver = self.device._driver
        original = driver.click.side_effect
        driver.click.side_effect = RuntimeError("offline action failure")
        try:
            self.device.click(point=(2, 3))
        except RuntimeError:
            pass
        finally:
            driver.click.side_effect = original

    def test_b(self):
        self.save("B")

    def test_c(self):
        self.save("C")
        self.device.click(point=(2, 3))
'''

_RUNNER = '''
import socket
import subprocess
import sys
from pathlib import Path
from exfw.models.dynamic.runner import config, main

def denied(*args, **kwargs):
    raise AssertionError("offline runner forbids real devices/network/processes")

socket.socket.connect = denied
socket.create_connection = denied
config.read_batch_builds = lambda specs: {bed: ("Offline", "v1") for bed in specs}
original_popen = subprocess.Popen

def pytest_only(command, **kwargs):
    assert command[:3] == [sys.executable, "-m", "pytest"]
    assert str(Path(__file__).parent) in command
    return original_popen(command, **kwargs)

subprocess.Popen = pytest_only
raise SystemExit(main.main(["--project-config", "project.yaml"]))
'''


def _project(tmp_path, *, rounds, beds=("lab_a",)):
    execution = {"name": "dynamic-baseline", "output_dir": "outputs"}
    if rounds is not None:
        execution["rounds"] = rounds
    config = {
        "execution": execution,
        "testbeds": {bed: {"devices": [
            {"name": "main", "serial": "OFFLINE-" + bed, "driver": "adb"},
        ]} for bed in beds},
        "test_models": {"dynamic_model": {
            "steps": {"screenshot": False},
            "analysis": {"enabled": False}, "upload": {"enabled": False},
            "runner": {"case_dir": ".", "generate_report": False},
        }},
    }
    config_text = yaml.safe_dump(config, sort_keys=False)
    (tmp_path / "project.yaml").write_text(config_text, encoding="utf-8")
    (tmp_path / "conftest.py").write_text(_CAPTURE_CONFTEST + _EXTRA_CONFTEST, encoding="utf-8")
    (tmp_path / "test_baseline.py").write_text(_CASES, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    # Also keep runner progress files and child Python caches in this sandbox.
    (tmp_path / "temp").mkdir()
    return config_text


def _execute(tmp_path, arguments, *, expected_code=0):
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
           "PYTEST_ADDOPTS": "-q --tb=short -p no:cacheprovider", "PYTHONUTF8": "1",
           "PYTHONPATH": str(_ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1",
           "TMP": str(tmp_path / "temp"), "TEMP": str(tmp_path / "temp")}
    for name in ("PYTEST_PLUGINS", "EXFW_RUNNER_MODE", "EXFW_PROGRESS_FILE"):
        env.pop(name, None)
    result = subprocess.run([sys.executable, *arguments], cwd=tmp_path, env=env,
                            capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == expected_code, result.stdout + result.stderr


def _check_session(tmp_path, bed, rounds):
    count = rounds or 1
    session_dir = tmp_path / "outputs/dynamic-baseline" / bed
    session = json.loads((session_dir / "session_result.json").read_text(encoding="utf-8"))
    assert session["schema_version"] == 2
    assert session["artifact_layout"] == "round"
    assert session["testbed"] == bed
    assert Path(session["output_dir"]) == session_dir
    assert session["exitstatus"] == 0
    assert session["summary"] == {"total": count * 3, "passed": count * 3,
                                  "failed": 0, "skipped": 0, "error": 0}
    assert [r["round"] for r in session["rounds"]] == list(range(1, count + 1))
    dynamic = session["extensions"]["dynamic_model"]
    assert dynamic["capture_enabled"] is True
    assert dynamic["analysis_enabled"] is dynamic["upload_enabled"] is False
    expected_files = set()
    for number, round_result in enumerate(session["rounds"], 1):
        assert [case["case_name"] for case in round_result["cases"]] == ["test_a", "test_b", "test_c"]
        for label, case, stats in zip("ABC", round_result["cases"],
                                      ({"click": 1, "swipe": 2, "home_slide": 3, "home": 1}, {}, {"click": 1})):
            nodeid = f"test_baseline.py::TestBaseline::test_{label.lower()}"
            case_id = f"test_{label.lower()}_{hashlib.sha1(nodeid.encode()).hexdigest()[:8]}"
            relative = Path(f"round_{number:03d}") / case_id
            assert case["nodeid"] == nodeid
            assert case["case_id"] == case_id
            assert case["outcome"] == "passed" and case["failure"] is None
            assert [step["description"] for step in case["steps"]] == [label]
            extension = case["extensions"]["dynamic_model"]
            assert extension["action_stats"] == stats
            assert extension["capture"] == {"logs": [], "traces": [], "errors": []}
            assert set(case["artifacts"]) == {"case_dir", "logs_dir", "pictures_dir", "traces_dir"}
            for key, suffix in (("case_dir", ""), ("logs_dir", "logs"),
                                ("pictures_dir", "pictures"), ("traces_dir", "traces")):
                assert Path(case["artifacts"][key]) == relative / suffix
                assert (session_dir / case["artifacts"][key]).is_dir()
            for directory in ("logs", "pictures", "traces"):
                attachment = relative / directory / "attachment.txt"
                expected_files.add(attachment.as_posix())
                assert (session_dir / attachment).read_text(encoding="utf-8") == label
    assert {p.relative_to(session_dir).as_posix()
            for p in session_dir.glob("round_*/**/attachment.txt")} == expected_files
    assert {p.name for p in session_dir.glob("round_*")} == {f"round_{n:03d}" for n in range(1, count + 1)}
    assert (session_dir / "execution.log").is_file()
    assert (session_dir / "main_device_info.json").is_file()
    assert not list(session_dir.rglob("repeat_*"))
    assert not list(session_dir.rglob("parsed_results.json"))
    events = json.loads((tmp_path / f"{bed}-events.json").read_text(encoding="utf-8"))
    # Four session writes, two per case (capture and teardown), one per round.
    assert events.count("session_result.json") == 4 + 2 * (count * 3) + count
    assert [e for e in events if e.startswith("body_")] == ["body_A", "body_B", "body_C"] * count
    lifecycle = [e for e in events if e in {"round_start", "case_start", "case_stop", "round_stop"}]
    one_round = ["case_start", "case_stop"] * 3
    assert lifecycle == ["round_start", *one_round, "round_stop"] * count
    for scope in ("module", "class"):
        assert [e for e in events if e.startswith(scope + "_")] == [scope + "_setup", scope + "_teardown"] * count
    assert events.count("device_time") == count * 3
    assert events.count("device_closed") == events.count("capture_init") == 1
    assert "external_io" not in events
    return session


@pytest.mark.parametrize("rounds", [None, 1, 2], ids=["omitted", "explicit_one", "two_rounds"])
def test_dynamic_single_bed_round_baseline(tmp_path, rounds):
    original = _project(tmp_path, rounds=rounds)
    _execute(tmp_path, ["-m", "pytest", "--project-config", "project.yaml",
                        "--testbed", "lab_a", "test_baseline.py"])
    _check_session(tmp_path, "lab_a", rounds)
    assert (tmp_path / "project.yaml").read_text(encoding="utf-8") == original

    assert not list(tmp_path.rglob("task_result.json"))


def test_dynamic_unnamed_session_keeps_bed_and_round(tmp_path):
    config = yaml.safe_load(_project(tmp_path, rounds=None))
    del config["execution"]
    config["testbeds"]["lab_a"]["devices"].insert(
        0, {"name": "peer", "serial": "OFFLINE-PEER", "driver": "adb"},
    )
    (tmp_path / "project.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    for _ in range(2):
        _execute(tmp_path, ["-m", "pytest", "--testbed", "lab_a", "test_baseline.py"])
    tasks = list((tmp_path / "outputs").iterdir())
    assert len(tasks) == 2
    for task in tasks:
        session = task / "lab_a"
        assert (session / "session_result.json").is_file()
        assert len(list((session / "round_001").glob("test_*"))) == 3
        info = json.loads((session / "main_device_info.json").read_text(encoding="utf-8"))
        assert info["serial"] == "OFFLINE-lab_a"


def test_dynamic_runner_runs_complete_suite_on_each_bed(tmp_path):
    original = _project(tmp_path, rounds=2, beds=("lab_a", "lab_b"))
    (tmp_path / "run_offline.py").write_text(_RUNNER, encoding="utf-8")
    _execute(tmp_path, ["run_offline.py"])
    output_dir = tmp_path / "outputs/dynamic-baseline"
    task = json.loads((output_dir / "task_result.json").read_text(encoding="utf-8"))
    assert task["status"] == "completed" and task["rounds"] == 2
    assert task["output_dir"] == "." and Path(task["case_dir"]) == tmp_path
    assert task["summary"] == {"total": 2, "completed": 2, "failed": 0, "interrupted": 0, "pending": 0}
    assert [item["testbed"] for item in task["tasks"]] == ["lab_a", "lab_b"]
    for item in task["tasks"]:
        bed = item["testbed"]
        command = item["command"]
        assert command[:3] == [sys.executable, "-m", "pytest"]
        assert command.count(str(tmp_path)) == 1
        options = [value for value in command[3:] if value != str(tmp_path)]
        pairs = list(zip(options[::2], options[1::2], strict=True))
        assert {key: value for key, value in pairs if key != "-p"} == {
            "--project-config": str(tmp_path / "project.yaml"),
            "--testbed": bed, "--task-id": task["task_id"],
        }
        assert {value for key, value in pairs if key == "-p"} <= {
            "exfw.pytest_framework.plugin", "exfw.models.dynamic.dynamic_pytest.plugin",
            "exfw.models.dynamic.dynamic_pytest.progress_events",
        }
        assert ("-p", "exfw.models.dynamic.dynamic_pytest.progress_events") in pairs
        assert item["output_dir"] == bed
        assert item["session_result"] == f"{bed}/session_result.json"
        assert item["exit_code"] == 0 and item["status"] == "completed"
        session = _check_session(tmp_path, bed, 2)
        assert session["extensions"]["dynamic_model"]["task_id"] == task["task_id"]
    assert (output_dir / "runner.log").is_file()
    assert (output_dir / "execution_report.html").is_file()
    assert (tmp_path / "project.yaml").read_text(encoding="utf-8") == original


def test_runner_completes_with_all_or_some_cases_failed(tmp_path):
    _project(tmp_path, rounds=1, beds=("lab_a", "lab_b"))
    (tmp_path / "test_baseline.py").write_text("""
from exfw.models.dynamic import DynamicCase


class TestFailures(DynamicCase):
    def test_first(self):
        self.device.click(point=(2, 3))
        assert False, "模拟业务失败"

    def test_second(self):
        self.device.swipe(start=(1, 1), end=(2, 2), times=2, interval=0)
        assert self.case_artifacts.root_dir.name == "lab_b"
""", encoding="utf-8")
    (tmp_path / "run_offline.py").write_text(_RUNNER, encoding="utf-8")
    _execute(tmp_path, ["run_offline.py"])

    root = tmp_path / "outputs/dynamic-baseline"
    batch = json.loads((root / "task_result.json").read_bytes())
    assert batch["status"] == "completed"
    assert batch["summary"]["completed"] == 2 and batch["summary"]["failed"] == 0
    for task in batch["tasks"]:
        assert task["status"] == "completed" and task["exit_code"] == 1
        session = json.loads((root / task["session_result"]).read_bytes())
        assert session["exitstatus"] == 1
        assert session["summary"]["failed"] == (2 if task["testbed"] == "lab_a" else 1)
        first, second = session["rounds"][0]["cases"]
        assert first["outcome"] == "failed"
        assert first["extensions"]["dynamic_model"]["action_stats"] == {"click": 1}
        assert second["extensions"]["dynamic_model"]["action_stats"] == {"swipe": 2}


def test_runner_rejects_collect_only_despite_zero_exit(tmp_path):
    _project(tmp_path, rounds=1)
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = --collect-only\n", encoding="utf-8")
    (tmp_path / "run_offline.py").write_text(_RUNNER, encoding="utf-8")
    _execute(tmp_path, ["run_offline.py"], expected_code=1)

    batch = json.loads((tmp_path / "outputs/dynamic-baseline/task_result.json").read_bytes())
    [task] = batch["tasks"]
    assert task["exit_code"] == 0
    assert batch["status"] == task["status"] == "failed"
    assert batch["summary"]["completed"] == 0 and task["error"]


_ROLE_CONFTEST = '''
from exfw.replay.context import get_current_replay_engine

case_wrappers = []
case_recorders = []


@pytest.fixture(scope="session")
def devices(pytestconfig):
    for mapping in _original_devices():
        main = mapping["main"]
        bed = pytestconfig.getoption("testbed")
        main.serial = "OFFLINE-" + bed
        aux = Mock(serial="OFFLINE-AUX-" + bed)
        aux.click.side_effect = lambda **kwargs: record("aux_click")
        yield {"aux": aux, "main": main}
        assert get_current_replay_engine() is None


def sample_main_time(adb):
    record("time_main:" + adb.serial)
    return None


time_sync.capture_android_device_time_context = sample_main_time


def record_capture_serial(method):
    def checked(self, **kwargs):
        record("capture_main:" + self.adb.serial)
        return method(self, **kwargs)
    return checked


for method in ("prepare_case", "finish_case", "start_round_capture", "stop_round_capture"):
    setattr(CaptureService, method, record_capture_serial(getattr(CaptureService, method)))
'''

_ROLE_CASES = '''
from unittest.mock import Mock

from conftest import case_recorders, case_wrappers, record
from exfw.models.dynamic import DynamicCase, DynamicReplayCase
from exfw.models.dynamic.device import DynamicDevice
from exfw.pytest_framework import DeviceCase
from exfw.replay.context import get_current_replay_engine


class TestDynamicRoles(DynamicCase):
    def test_roles(self, devices):
        assert isinstance(self, DeviceCase)
        assert self.devices is devices
        assert list(devices) == ["aux", "main"]
        assert all(not isinstance(driver, DynamicDevice) for driver in devices.values())
        assert isinstance(self.device, DynamicDevice)
        assert self.device is self.device
        assert self.device._driver is devices["main"]
        assert all(self.device is not old for old in case_wrappers)
        assert all(self.action_stats is not old for old in case_recorders)
        case_wrappers.append(self.device)
        case_recorders.append(self.action_stats)
        assert self.device.action_stats is self.action_stats
        assert self.action_stats.snapshot() == {}

        self.devices["aux"].click(point=(1, 1))
        assert self.action_stats.snapshot() == {}
        self.device.click(point=(2, 3))
        assert self.action_stats.snapshot() == {"click": 1}
        assert self.popup_handler.device is self.device
        assert self.page_waiter.device is self.device
        assert self.page_waiter.popup_handler is self.popup_handler
        assert self.page_waiter.wait_activity("offline.Main", timeout=0.1, interval=0.01)
        self.popup_handler.popup_detector = Mock()
        self.popup_handler.popup_detector.detect_watcher.return_value = ("click", (3, 4))
        assert self.popup_handler.handle(watcher=[{"offline": True}])
        assert self.action_stats.snapshot() == {"click": 2}
        assert self.devices is devices and self.devices["main"] is self.device._driver
        record("roles_checked")


class TestDynamicReplay(DynamicReplayCase):
    def test_replay(self, devices):
        # This sandbox deliberately supplies no primary_device fixture.
        assert self.replay_device is devices["main"]
        assert get_current_replay_engine() is self.replay_engine
        assert self.replay_engine.replay_enabled is True
        before = devices["main"].back.call_count
        self.recovery_step(1)
        assert devices["main"].back.call_count == before + 1
        devices["aux"].back.assert_not_called()
        record("replay_checked")
'''


def test_dynamic_roles_and_replay_on_each_bed(tmp_path):
    _project(tmp_path, rounds=2, beds=("lab_a", "lab_b"))
    config = yaml.safe_load((tmp_path / "project.yaml").read_text(encoding="utf-8"))
    for bed, settings in config["testbeds"].items():
        settings["devices"].insert(0, {
            "name": "aux", "serial": "OFFLINE-AUX-" + bed, "driver": "adb",
        })
    original = yaml.safe_dump(config, sort_keys=False)
    (tmp_path / "project.yaml").write_text(original, encoding="utf-8")
    (tmp_path / "conftest.py").write_text(
        _CAPTURE_CONFTEST + _EXTRA_CONFTEST + _ROLE_CONFTEST, encoding="utf-8",
    )
    (tmp_path / "test_baseline.py").write_text(_ROLE_CASES, encoding="utf-8")
    (tmp_path / "run_offline.py").write_text(_RUNNER, encoding="utf-8")
    _execute(tmp_path, ["run_offline.py"])
    for bed in config["testbeds"]:
        output = tmp_path / "outputs/dynamic-baseline" / bed
        session = json.loads((output / "session_result.json").read_text(encoding="utf-8"))
        assert session["summary"] == {"total": 4, "passed": 4, "failed": 0, "skipped": 0, "error": 0}
        assert [round_["round"] for round_ in session["rounds"]] == [1, 2]
        for round_ in session["rounds"]:
            roles, replay = round_["cases"]
            assert [roles["case_name"], replay["case_name"]] == ["test_roles", "test_replay"]
            assert roles["extensions"]["dynamic_model"]["action_stats"] == {"click": 2}
            assert all(not case["extensions"]["dynamic_model"]["capture"]["errors"]
                       for case in (roles, replay))
        info = json.loads((output / "main_device_info.json").read_text(encoding="utf-8"))
        assert info["serial"] == "OFFLINE-" + bed
        events = json.loads((tmp_path / f"{bed}-events.json").read_text(encoding="utf-8"))
        assert [event for event in events if event.startswith("time_main:")] == ["time_main:OFFLINE-" + bed] * 4
        assert [event for event in events if event.startswith("capture_main:")] == ["capture_main:OFFLINE-" + bed] * 12
        assert events.count("roles_checked") == events.count("replay_checked") == 2
        assert events.count("aux_click") == 2 and events.count("device_click") == 4
        assert "external_io" not in events
    assert (tmp_path / "project.yaml").read_text(encoding="utf-8") == original


@pytest.mark.parametrize("invalid", ["missing_main", "shared_aux"])
def test_dynamic_runner_rejects_invalid_roles_before_device_io(tmp_path, monkeypatch, invalid):
    from exfw.models.dynamic.runner import config as runner_config

    config = yaml.safe_load(_project(tmp_path, rounds=1, beds=("lab_a", "lab_b")))
    if invalid == "missing_main":
        config["testbeds"]["lab_a"]["devices"][0]["name"] = "aux"
        message = "main"
    else:
        for settings in config["testbeds"].values():
            settings["devices"].insert(0, {"name": "aux", "serial": "SHARED-AUX", "driver": "adb"})
        message = "SHARED-AUX"
    (tmp_path / "project.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    monkeypatch.setattr(runner_config, "read_batch_builds", lambda specs: pytest.fail("unexpected device I/O"))
    with pytest.raises(ValueError, match=message):
        runner_config.load_dynamic_runner_plan(tmp_path / "project.yaml")
