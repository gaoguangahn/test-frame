"""Exercise the installed pytest hooks against temporary projects, without a phone."""
import json
import os
from pathlib import Path
import subprocess
import sys

import yaml

_ROOT = Path(__file__).resolve().parents[2]
_CORE = 'exfw.pytest_framework.plugin'
_DYNAMIC = 'exfw.models.dynamic.dynamic_pytest.plugin'


def _project(root, source, *, beds=1, dynamic=False, execution=None):
    config: dict = {"testbeds": {
        f"lab_{i}": {"devices": [{"name": "main", "serial": f"sim_{i}", "driver": "adb"}]}
        for i in range(beds)
    }}
    if execution is not None:
        config["execution"] = execution
    plugins = [_CORE]
    if dynamic:
        # Selecting non-dynamic cases must not even parse this deliberately invalid setting.
        plugins.append(_DYNAMIC)
        config["test_models"] = {"dynamic_model": {"capture": {"enabled": "invalid"}, "unknown": True}}
    (root / "project.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (root / "conftest.py").write_text(f"""import pytest
from pathlib import Path
pytest_plugins = {plugins!r}

@pytest.fixture(scope="session")
def devices(device_specs):
    Path("devices.txt").write_text(",".join(spec.serial for spec in device_specs))
    return {{spec.name: object() for spec in device_specs}}
""", encoding="utf-8")
    (root / "test_demo.py").write_text(source, encoding="utf-8")


def _run(root, *args, status=0):
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": "",
           "PYTHONPATH": str(_ROOT / "src"), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTEST_PLUGINS", None)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args],
        cwd=root, env=env, capture_output=True, encoding="utf-8", timeout=45,
    )
    log = result.stdout + result.stderr
    assert result.returncode == status, log
    return log


def _read(directory):
    data = json.loads((directory / "session_result.json").read_text(encoding="utf-8"))
    assert data["schema_version"] == 3 and data["artifact_layout"] == "case"
    assert "rounds" not in data and "dynamic_model" not in data["extensions"]
    return data


def test_generic_only_in_mixed_collection(tmp_path):
    _project(tmp_path, """
from exfw.models.generic import GenericCase
from exfw.models.dynamic import DynamicCase

class TestOrdinary(GenericCase):
    def test_search(self):
        self.step("search")
        assert self.current_round is None
        path = self.case_artifacts.case_dir / "search.log"
        path.parent.mkdir(parents=True)
        path.write_text("ok")

class TestPerformance(DynamicCase):
    def test_dynamic(self):
        raise AssertionError("filtered")
""", dynamic=True, execution={"name": "smoke", "rounds": 3})
    _run(tmp_path, "--collect-only")
    assert not (tmp_path / "outputs").exists()
    _run(tmp_path, "-k", "missing", status=5)
    assert not (tmp_path / "outputs").exists()
    _run(tmp_path, status=4)
    assert not (tmp_path / "devices.txt").exists()
    assert not (tmp_path / "outputs").exists()
    log = _run(tmp_path, "-k", "search")
    assert "第 1 轮" not in log
    run = tmp_path / "outputs/smoke"
    data = _read(run)
    assert data["testbed"] == "lab_0" and data["summary"]["total"] == 1
    assert (tmp_path / "devices.txt").read_text() == "sim_0"
    [case] = data["cases"]
    assert "round" not in case and "repeat" not in case
    assert case["artifacts"]["case_dir"] == case["case_id"]
    assert (run / case["case_id"] / "search.log").is_file()
    assert not (run / "lab_0").exists() and not (run / "round_001").exists()
    _run(tmp_path, "-k", "search", status=4)


def test_no_device_does_not_need_a_bed_or_reuse_unnamed_task(tmp_path):
    _project(tmp_path, "def test_plain(): pass", beds=2, dynamic=True, execution={"rounds": 4})
    for _ in range(2):
        _run(tmp_path)
    runs = list((tmp_path / "outputs").iterdir())
    assert len(runs) == 2
    for run in runs:
        data = _read(run)
        assert data["testbed"] is None and data["devices"] == []
        assert data["summary"]["total"] == 1
        assert "round" not in data["cases"][0]
        assert set(p.name for p in run.iterdir()) == {"execution.log", "session_result.json"}
    assert not (tmp_path / "devices.txt").exists()


def test_explicit_testbed_and_batch_scope(tmp_path):
    _project(tmp_path, """
from exfw.models.generic import GenericCase

class TestDevice(GenericCase):
    def test_device(self):
        assert self.device is self.devices["main"]
""", beds=2, execution={"name": "batch"})
    assert "--testbed" in _run(tmp_path, status=4)
    assert not (tmp_path / "devices.txt").exists()
    for i in range(2):
        bed = f"lab_{i}"
        _run(tmp_path, "--testbed", bed, "--task-id", "shared")
        assert (tmp_path / "devices.txt").read_text() == f"sim_{i}"
        assert _read(tmp_path / "outputs/batch" / bed)["task_id"] == "shared"


def test_only_repeats_share_a_case_directory(tmp_path):
    _project(tmp_path, """
import pytest

@pytest.mark.parametrize("value", ["alpha", "B-repeat_001"])
@pytest.mark.exfw_repeat(2)
def test_repeated(value, case_artifacts):
    path = case_artifacts.case_dir / "value.txt"
    path.parent.mkdir(parents=True)
    path.write_text(value)
    assert case_artifacts.repeat_no == 2
""", beds=0, execution={"name": "repeat"})
    _run(tmp_path, status=1)
    root = tmp_path / "outputs/repeat"
    cases = _read(root)["cases"]
    assert [c["outcome"] for c in cases] == ["failed", "passed"] * 2
    assert len({c["case_id"] for c in cases}) == 2
    assert len({c["nodeid"] for c in cases}) == 4
    for case, value in zip(cases, ["alpha"] * 2 + ["B-repeat_001"] * 2, strict=True):
        assert "round" not in case
        relative = Path(case["case_id"]) / f"repeat_{case['repeat']:03d}"
        assert relative == Path(case["artifacts"]["case_dir"])
        assert (root / relative / "value.txt").read_text() == value


def test_debug_setup_failure_uses_the_current_case_path(tmp_path):
    _project(tmp_path, """
import pytest
from exfw.debug import plugin

def capture(device, directory, *args):
    directory.mkdir(parents=True)
    (directory / "scene.json").write_text("{}")
    return {}

plugin.capture_scene = capture

# 和 devices 同作用域，在 funcargs 填完前失败。
@pytest.fixture(scope="session")
def failed(devices):
    raise RuntimeError("intentional setup error")

def test_setup(failed): pass
""")
    _run(tmp_path, "-p", "exfw.debug.plugin", status=1)
    [run] = (tmp_path / "outputs/debug_runs").iterdir()
    [case] = _read(run)["cases"]
    assert case["failure"]["phase"] == "setup"
    assert Path(case["artifacts"]["debug_dir"]) == Path(case["case_id"]) / "debug"
    assert (run / case["artifacts"]["debug_dir"] / "scene.json").is_file()


def test_display_directory_fixture_lifecycle_with_debug_rounds(tmp_path):
    _project(tmp_path, """
import pytest
from exfw.models.generic import GenericCase

class TestSibling(GenericCase):
    def test_outside_display(self, request):
        with pytest.raises(pytest.FixtureLookupError):
            request.getfixturevalue("case_setup")
        assert not hasattr(self, "display_config")
        self.step("sibling")
""")
    display = tmp_path / "tests/display"
    display.mkdir(parents=True)
    sibling = tmp_path / "tests/generic"
    sibling.mkdir()
    (tmp_path / "test_demo.py").rename(sibling / "test_generic.py")
    (display / "conftest.py").write_text("""
from pathlib import Path
from types import SimpleNamespace
import pytest
from exfw.models.display import base_case

def event(description):
    with Path("display_events.txt").open("a") as stream:
        stream.write(description + "\\n")

class DisplayConfig:
    def __init__(self, device):
        self.device = device
        self.active = True

    def close(self):
        self.active = False
        event("config close")

base_case.DisplayConfig = DisplayConfig

@pytest.fixture(scope="session")
def devices(device_specs):
    return {spec.name: SimpleNamespace(serial=spec.serial) for spec in device_specs}

@pytest.fixture
def case_setup(request):
    case = request.instance
    assert case.device.serial == "sim_0"
    assert case.display_config.device is case.device
    assert case.display_config.active
    case.step("fixture setup")
    event("fixture setup")
    yield
    assert case.device.serial == "sim_0"
    assert case.display_config.active
    case.step("fixture cleanup")
    event("fixture cleanup")
""", encoding="utf-8")
    (display / "test_display.py").write_text("""
from exfw.models.display import DisplayCase

class TestDisplay(DisplayCase):
    def test_display(self, case_setup):
        assert self.display_config.active
        self.step("body")
""", encoding="utf-8")
    _run(tmp_path, "-p", "exfw.debug.plugin", "--exfw-rounds", "2")
    [run] = (tmp_path / "outputs/debug_runs").iterdir()
    data = _read(run)
    assert data["summary"]["total"] == 4
    cases = data["cases"]
    assert [case["round"] for case in cases] == [1, 1, 2, 2]
    for case in cases:
        expected = (["fixture setup", "body", "fixture cleanup"]
                    if "test_display.py" in case["nodeid"] else ["sibling"])
        assert [step["description"] for step in case["steps"]] == expected
    assert (tmp_path / "display_events.txt").read_text().splitlines() == [
        "fixture setup", "fixture cleanup", "config close",
    ] * 2


def test_rounds_repeat_and_time_reset(tmp_path):
    _project(tmp_path, """
import pytest
from exfw.pytest_framework.core.time_context import CaseTimeContext, set_case_time_context

def test_a(request, current_round):
    if current_round == 1:
        set_case_time_context(request.node, CaseTimeContext("device", 42))

@pytest.mark.exfw_repeat(3)
def test_b(case_artifacts):
    case_artifacts.case_dir.mkdir(parents=True)

def test_c(): pass
""", beds=0, execution={"name": "suite"})
    _run(tmp_path, "--exfw-rounds", "2")
    data = _read(tmp_path / "outputs/suite")
    assert data["summary"]["total"] == 10
    cases = data["cases"]
    assert cases[0]["time_source"] == "device" and cases[5]["time_source"] is None
    for number, group in enumerate((cases[:5], cases[5:]), 1):
        assert [c["round"] for c in group] == [number] * 5
        assert [c.get("repeat") for c in group] == [None, 1, 2, 3, None]
        for case in group[1:4]:
            path = Path(f"round_{number:03d}") / case["case_id"] / f"repeat_{case['repeat']:03d}"
            assert Path(case["artifacts"]["case_dir"]) == path


def test_rounds_isolate_instances_and_report_data(tmp_path):
    _project(tmp_path, """
import sys
import pytest
from exfw.pytest_framework import Step

class TestState:
    @pytest.mark.parametrize("value", ["a", "b"])
    def test_state(self, value, current_round, request, record_property):
        assert self is request.instance
        print(value, getattr(self, "previous", "new"))
        print(current_round, file=sys.stderr)
        self.previous = current_round
        record_property("observed", current_round)
        Step(value)
""", beds=0)
    with (tmp_path / "conftest.py").open("a", encoding="utf-8") as stream:
        stream.write("""
import json

def pytest_collection_modifyitems(items):
    for item in items:
        item.user_properties.append(("suite", "probe"))

def pytest_runtest_logreport(report):
    if report.when == "call":
        row = [report.capstdout, report.capstderr, report.user_properties]
        with Path("reports.jsonl").open("a") as stream:
            print(json.dumps(row), file=stream)
""")
    _run(tmp_path, "--exfw-rounds", "2")
    assert [json.loads(line) for line in (tmp_path / "reports.jsonl").read_text().splitlines()] == [
        [f"{value} new\n", f"{number}\n", [["suite", "probe"], ["exfw_round", number], ["observed", number]]]
        for number in (1, 2) for value in ("a", "b")
    ]
