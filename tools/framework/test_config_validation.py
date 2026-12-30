"""无效配置不能触发 runner 设备探测或占用 pytest 任务目录。"""
from pathlib import PureWindowsPath
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

from exfw.models.dynamic.dynamic_pytest import plugin
from exfw.models.dynamic.preset.__main__ import load_main_serials
from exfw.models.dynamic.runner import config as runner
from exfw.project_config import load_project_config
from exfw.pytest_framework.core.config_loader import TestbedConfig as ProjectWithBeds


def test_duplicate_keys_preserve_explicit_yaml_merge_overrides(tmp_path):
    path = tmp_path / "project.yaml"
    base = """testbeds:
  first:
    devices:
      - &base {driver: adb, name: main, serial: OFFLINE}
      - {<<: *base, name: aux, serial: PEER}
"""
    path.write_text(base, encoding="utf-8")
    main, peer = load_project_config(path, ProjectWithBeds).testbeds["first"].devices
    assert (main.name, main.driver) == ("main", "adb")
    assert (peer.name, peer.serial, peer.driver) == ("aux", "PEER", "adb")

    path.write_text(base + "  first: {}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="第 6 行.*重复.*first"):
        load_project_config(path, ProjectWithBeds)


def _project() -> dict:
    return {
        "execution": {"name": "probe"},
        "testbeds": {"lab": {"devices": [{"name": "main", "serial": "OFFLINE", "driver": "adb"}]}},
        "test_models": {"dynamic_model": {"runner": {"case_dir": "."}}},
    }


def _session(tmp_path, *, debug=False):
    config = SimpleNamespace(
        stash={}, rootpath=tmp_path, getoption=lambda _: None,
        option=SimpleNamespace(collectonly=False),
        pluginmanager=SimpleNamespace(hasplugin=lambda _: debug),
    )
    item = SimpleNamespace(fixturenames=["dynamic_model_config"], get_closest_marker=lambda _: None)
    return Mock(spec=pytest.Session, items=[item], testsfailed=0, config=config)


def _reject_before_io(tmp_path, monkeypatch, project, *errors):
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(project), encoding="utf-8")
    monkeypatch.setattr(runner, "read_batch_builds", lambda _: pytest.fail("unexpected device I/O"))
    with pytest.raises(ValueError) as plan:
        runner.load_dynamic_runner_plan(path)
    for debug in (False, True):
        with pytest.raises(pytest.UsageError) as run:
            next(plugin.pytest_collection_finish(_session(tmp_path, debug=debug)))
        for field in errors:
            assert field in str(plan.value)
            assert field in str(run.value)
    assert not (tmp_path / "outputs").exists()


@pytest.mark.parametrize("device, settings, message", [
    ({"name": " main"}, {}, "name"),
    ({"serial": "OFFLINE "}, {}, "serial"),
    ({"driver": "unknown"}, {}, "unknown"),
    ({"driver": "robot"}, {}, "robot"),
    ({}, {"steps": {"screenshot": "false"}}, "screenshot"),
    ({}, {"upload": {"enabled": True, "remote_output_dir": "relative"}}, "remote_output_dir"),
    ({}, {"capture": {"enable": True}}, "capture.enable"),
    ({}, {"runner": {"case_dir": ".", "generate_report": 1}}, "runner.generate_report"),
    ({}, {"typo": {}}, "dynamic_model.typo"),
])
def test_invalid_plan_fails_before_probing_devices_or_creating_outputs(
    tmp_path, monkeypatch, device, settings, message,
):
    project = _project()
    project["testbeds"]["lab"]["devices"][0].update(device)
    project["test_models"]["dynamic_model"].update(settings)
    _reject_before_io(tmp_path, monkeypatch, project, message)


def test_accumulated_validation_reports_fields_across_sections(tmp_path, monkeypatch):
    project = _project()
    project["typo_root"] = 1
    project["execution"].update(rounds=None, invalid_output="folder")
    project["testbeds"]["lab"]["devices"][0].update(serial=" OFFLINE", driver="robot", typo=True)
    project["test_models"]["dynamic_model"].update(steps={"screenshot": 1}, runner={"case_dir": ".", "bad": 0})
    _reject_before_io(tmp_path, monkeypatch, project, "typo_root", "execution.rounds", "execution.invalid_output",
                      "devices.0.serial", "devices.0.driver", "devices.0.typo", "steps.screenshot", "runner.bad")


@pytest.mark.parametrize("rounds", [True, 0, -1, "1"])
def test_execution_rounds_requires_positive_integer(tmp_path, monkeypatch, rounds):
    project = _project()
    project["execution"]["rounds"] = rounds
    _reject_before_io(tmp_path, monkeypatch, project, "execution.rounds")


def test_retired_options_are_not_silently_ignored(tmp_path, monkeypatch):
    project = _project()
    project["execution"].update(remote_output_dir=r"\\nas\reports", path_mapping={})
    settings = project["test_models"]["dynamic_model"]
    settings["steps"] = {"picture_dir": "pictures", "filename_max_length": 80}
    settings["runner"].update(rounds=1, test_path=".", name="legacy", test_name="old", output_dir="out")
    _reject_before_io(tmp_path, monkeypatch, project, "execution.remote_output_dir", "execution.path_mapping",
                      "steps.picture_dir", "steps.filename_max_length", "runner.rounds", "runner.test_path",
                      "runner.name", "runner.test_name", "runner.output_dir")


@pytest.mark.parametrize("settings", [None, {"case_dir": "missing"}])
def test_only_runner_requires_an_existing_case_directory(tmp_path, monkeypatch, settings):
    project = _project()
    project["test_models"]["dynamic_model"] = {} if settings is None else {"runner": settings}
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(project), encoding="utf-8")
    monkeypatch.setattr(runner, "read_batch_builds", lambda _: pytest.fail("unexpected device I/O"))
    with pytest.raises(ValueError, match="case_dir"):
        runner.load_dynamic_runner_plan(path)
    assert not (tmp_path / "outputs").exists()
    run, _, main = plugin._build_dynamic_run_config(_session(tmp_path))
    assert main.serial == "OFFLINE"
    assert run.rounds == 1


@pytest.mark.parametrize("stage", ["capture", "analyse"])
def test_missing_profile_blocks_regular_pytest_but_not_debug(tmp_path, monkeypatch, stage):
    (tmp_path / "project.yaml").write_text(yaml.safe_dump(_project()), encoding="utf-8")
    monkeypatch.setattr(f"exfw.models.dynamic.{stage}.profile.__file__", str(tmp_path / "profile.py"))
    with pytest.raises(pytest.UsageError, match="profile.yaml"):
        next(plugin.pytest_collection_finish(_session(tmp_path)))
    assert not (tmp_path / "outputs").exists()
    next(plugin.pytest_collection_finish(_session(tmp_path, debug=True)))
    assert (tmp_path / "outputs/debug_runs").is_dir()
    assert not (tmp_path / "outputs/probe").exists()


def test_upload_remote_directory_keeps_task_name_and_local_path(tmp_path, monkeypatch):
    project = _project()
    project["test_models"]["unrelated"] = {"capture": {"enabled": "invalid"}}
    remote = r"\\nas\reports"
    project["test_models"]["dynamic_model"]["upload"] = {"enabled": True, "remote_output_dir": remote}
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(project), encoding="utf-8")
    monkeypatch.setattr(runner, "read_batch_builds", lambda _: {"lab": ("Offline", "v1")})
    plan, [task] = runner.load_dynamic_runner_plan(path)
    assert plan.rounds == 1 and plan.generate_report is True
    assert plan.result_dir == str(PureWindowsPath(remote) / "probe")
    assert task.output_dir == tmp_path / "outputs/probe/lab"
    assert not task.output_dir.exists()


def test_preset_reads_main_serials_without_runner_or_driver(tmp_path):
    path = tmp_path / "project.yaml"
    path.write_text(
        "testbeds:\n"
        "  first: {devices: [{name: main, serial: A}, {name: aux, serial: OTHER}]}\n"
        "  second: {devices: [{name: main, serial: B}]}\n"
        "  third: {devices: [{name: main, serial: A}]}\n", encoding="utf-8",
    )
    assert load_main_serials(path) == ["A", "B"]
    assert not (tmp_path / "outputs").exists()


def test_runner_reports_missing_fields_together_before_device_probe(tmp_path, monkeypatch):
    path = tmp_path / "project.yaml"
    path.write_text("testbeds: {lab: {devices: [{name: aux, driver: adb, serial: A}]}}", encoding="utf-8")
    monkeypatch.setattr(runner, "read_batch_builds", lambda _: pytest.fail("unexpected device I/O"))
    with pytest.raises(ValueError) as caught:
        runner.load_dynamic_runner_plan(path)
    for field in ("execution.name", "test_models.dynamic_model.runner.case_dir", "main"):
        assert field in str(caught.value)
    assert not (tmp_path / "outputs").exists()


def test_existing_task_is_rejected_before_runner_probes_devices(tmp_path, monkeypatch):
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(_project()), encoding="utf-8")
    task = tmp_path / "outputs/probe"
    task.mkdir(parents=True)
    monkeypatch.setattr(runner, "read_batch_builds", lambda _: pytest.fail("unexpected device I/O"))
    with pytest.raises(ValueError, match="execution.name"):
        runner.load_dynamic_runner_plan(path)
    assert not list(task.iterdir())


def test_pytest_only_requires_main_on_selected_bed(tmp_path):
    project = _project()
    project["testbeds"]["other"] = {"devices": [{"name": "aux", "serial": "B", "driver": "adb"}]}
    (tmp_path / "project.yaml").write_text(yaml.safe_dump(project), encoding="utf-8")
    session = _session(tmp_path)
    session.config.getoption = lambda key: "lab" if key == "--testbed" else None
    run, _, main = plugin._build_dynamic_run_config(session)
    assert main == run.device_specs[0]
    session.config.getoption = lambda key: "other" if key == "--testbed" else None
    with pytest.raises(ValueError, match="other.*main"):
        plugin._build_dynamic_run_config(session)


def test_upload_config_is_checked_before_device_io_only_when_enabled(tmp_path, monkeypatch):
    from exfw.models.dynamic.upload import service

    monkeypatch.setattr(service, "__file__", str(tmp_path / "service.py"))
    (tmp_path / "server.ini").write_text("[server]\nurl = invalid\n", encoding="utf-8")
    path = tmp_path / "project.yaml"
    project = _project()
    project["test_models"]["dynamic_model"].update(capture={"enabled": False}, upload={"enabled": True})
    path.write_text(yaml.safe_dump(project), encoding="utf-8")
    monkeypatch.setattr(runner, "read_batch_builds", lambda _: pytest.fail("unexpected device I/O"))
    with pytest.raises(ValueError, match="server.ini"):
        runner.load_dynamic_runner_plan(path)
    with pytest.raises(pytest.UsageError, match="server.ini"):
        next(plugin.pytest_collection_finish(_session(tmp_path)))
    assert not (tmp_path / "outputs").exists()
    _, debug, _ = plugin._build_dynamic_run_config(_session(tmp_path, debug=True))
    assert debug.prepare().upload_url is None
