"""动态模型进度只用于显示，不改变 pytest 执行与测试床结算。"""
import json
from pathlib import Path
from unittest.mock import Mock, call

import pytest

from exfw.models.dynamic.dynamic_pytest.progress_events import _emit
from exfw.models.dynamic.runner import main
from exfw.models.dynamic.runner.config import DynamicRunnerConfig, DynamicRunnerTask
from exfw.models.dynamic.runner.result import TaskResultStore, task_outcome
from exfw.models.dynamic.runner.terminal import ProgressFile


def test_progress_skips_malformed_lines_and_retries_partial_lines(tmp_path, monkeypatch):
    monkeypatch.setenv("EXFW_PROGRESS_FILE", str(tmp_path))
    _emit("start")  # 目录不可追加
    env = {}
    progress = ProgressFile("A", env)
    terminal = Mock()
    try:
        path = Path(env["EXFW_PROGRESS_FILE"])
        monkeypatch.setenv("EXFW_PROGRESS_FILE", str(path))
        _emit("bad", value=object())
        _emit("start", nodeid="中文")
        with path.open("ab") as stream:
            stream.write(b'\xff\n{"eve')
        progress.read(terminal)
        with path.open("ab") as stream:
            stream.write(b'nt":"finish"}\n')
        progress.read(terminal)
        progress.read(terminal)
        assert terminal.event.call_args_list == [
            call("A", {"event": "start", "nodeid": "中文"}), call("A", {"event": "finish"}),
        ]
    finally:
        progress.close()


def _session(config, task, exit_code):
    return {
        "testbed": task.testbed_name, "devices": [{"name": "main", "serial": task.main_serial}],
        "extensions": {"dynamic_model": {"task_id": config.task_id, "processing": {"analysis": {"failed": 1}}}},
        "exitstatus": exit_code, "summary": {"total": 1, "failed": exit_code},
    }


def test_progress_io_and_terminal_errors_do_not_interrupt_other_tasks(tmp_path, monkeypatch):
    config = DynamicRunnerConfig(tmp_path / "project.yaml", tmp_path, tmp_path, tmp_path)
    tasks = [DynamicRunnerTask(name, name, tmp_path / name) for name in ("a", "b")]
    for code, task in enumerate(tasks):
        task.output_dir.mkdir()
        (task.output_dir / "session_result.json").write_text(json.dumps(_session(config, task, code)), encoding="utf-8")
    terminal = Mock()
    terminal.event.side_effect = OSError("display lost")
    terminal.finish.side_effect = OSError("display lost")

    def launch(command, *, env, **kwargs):
        path = Path(env["EXFW_PROGRESS_FILE"])
        process = Mock()
        if command[command.index("--testbed") + 1] == "a":
            path.unlink()
            process.poll.return_value = 0
        else:
            path.write_bytes(b'{"event":"start"}\n')
            process.poll.return_value = 1
        return process

    monkeypatch.setattr(main.subprocess, "Popen", launch)
    results = main.run_tasks(runner_config=config, tasks=tasks, terminal=terminal)
    assert [(r["main_serial"], r["status"], r["exit_code"]) for r in results] == [
        ("a", "completed", 0), ("b", "completed", 1),
    ]
    terminal.event.assert_called_once_with("b", {"event": "start"})
    assert terminal.finish.call_count == 2


@pytest.mark.parametrize("override", [
    {"testbed": "wrong"}, {"devices": [{"name": "main", "serial": "other"}]},
    {"extensions": {"dynamic_model": {"task_id": "previous"}}},
    {"exitstatus": None}, {"exitstatus": 1}, {"summary": {"total": 0}},
])
def test_zero_exit_does_not_override_invalid_session(tmp_path, override):
    config = DynamicRunnerConfig(tmp_path / "project.yaml", tmp_path, tmp_path, tmp_path)
    task = DynamicRunnerTask("a", "A", tmp_path)
    data = {**_session(config, task, 0), **override}
    (tmp_path / "session_result.json").write_text(json.dumps(data), encoding="utf-8")
    result = task_outcome(config, task, 0)
    assert result["status"] == "failed" and result["processing"] is None


@pytest.mark.parametrize(("exit_code", "expected"), [(2, "interrupted"), (-9, "interrupted"), (4, "failed"), (5, "failed")])
def test_abnormal_bed_determines_batch_status(tmp_path, exit_code, expected):
    config = DynamicRunnerConfig(tmp_path / "project.yaml", tmp_path, tmp_path, tmp_path)
    tasks = [DynamicRunnerTask(name, name, tmp_path / name) for name in ("a", "b")]
    store = TaskResultStore(config, tasks, started_at=0)
    store.update("a", status="completed", exit_code=1)
    store.update("b", **task_outcome(config, tasks[1], exit_code), exit_code=exit_code)
    assert store.finish() == expected
    data = json.loads(store.path.read_bytes())
    assert data["status"] == expected
    assert data["summary"]["completed"] == data["summary"][expected] == 1
