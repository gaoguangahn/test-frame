"""验证录屏启动确认、正常封装退出及强制清理的错误报告。"""

import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from exfw.aw.device.android.capabilities.screen import ScreenCapability
from exfw.aw.device.errors import InvalidArgumentError, OperationError
from framework_tests.test_device_design import phone_driver


@pytest.fixture
def recorder(phone_driver, monkeypatch):
    _, driver = phone_driver
    state = SimpleNamespace(start_code=None, exit_code=0, hang=False,
                            complete=True, processes=[])

    class Process:
        def __init__(self, command, stdout, **options):
            self.pid = 1234
            self.command, self.options = command, options
            self.returncode = state.start_code
            self.path = Path(command[command.index("--record") + 1])
            self.path.write_bytes(b"video")
            self.events, self.killed = [], False
            assert stdout == subprocess.PIPE
            read_fd, write_fd = os.pipe()
            self.stdout = os.fdopen(read_fd, "rb")
            self._writer = os.fdopen(write_fd, "wb", buffering=0)
            self._writer.write(b"INFO: Recording started\n" if state.start_code is None
                               else b"ERROR: encoder startup failed\n")
            if state.start_code is not None:
                self._writer.close()
            state.processes.append(self)

        def poll(self):
            return self.returncode

        def wait(self, timeout):
            self.events.append("wait")
            if state.hang and not self.killed:
                raise subprocess.TimeoutExpired(self.command, timeout)
            if self.returncode is None:
                self.returncode = state.exit_code
                if state.complete:
                    self._writer.write(b"INFO: Recording complete\n")
                self._writer.close()
            return self.returncode

        def kill(self):
            self.events.append("kill")
            self.killed, self.returncode = True, -9
            self._writer.close()

        def terminate(self):
            pytest.fail("terminate must not be the normal recording stop mechanism")

    monkeypatch.setattr("exfw.aw.device.android.capabilities.screen.subprocess.Popen", Process)
    monkeypatch.setattr(driver.screen, "_interrupt", lambda process, timeout: process.events.append("ctrl_c"))
    return driver, state


def test_start_confirms_recording_without_a_log_file_in_hidden_console(recorder, tmp_path):
    driver, _ = recorder
    process = driver.start_snap(str(tmp_path / "screen.mp4"))
    assert process in driver.screen._recordings
    assert not process.path.with_suffix(".mp4.log").exists()
    if os.name == "nt":
        assert process.options["creationflags"] == subprocess.CREATE_NEW_CONSOLE
        assert process.options["startupinfo"].dwFlags & subprocess.STARTF_USESHOWWINDOW
        assert process.options["startupinfo"].wShowWindow == subprocess.SW_HIDE
    with pytest.raises(InvalidArgumentError, match="already being recorded"):
        driver.start_snap(str(process.path))
    driver.stop_snap(process)


def test_recording_can_explicitly_save_the_complete_log(recorder, tmp_path):
    driver, _ = recorder
    path = tmp_path / "screen.mp4"
    with driver.recording(str(path), save_log=True):
        pass
    text = path.with_suffix(".mp4.log").read_text()
    assert "Recording started" in text
    assert "Recording complete" in text


def test_recording_retains_only_a_bounded_tail_in_memory(recorder, tmp_path):
    driver, _ = recorder
    process = driver.start_snap(str(tmp_path / "screen.mp4"))
    output = driver.screen._recordings[process]
    process._writer.write(b"x" * 20000 + b"\n")
    driver.stop_snap(process)
    assert len(output.tail().encode()) <= 8192
    assert output.completed.is_set()
    assert not process.path.with_suffix(".mp4.log").exists()


def test_stop_sends_ctrl_c_waits_and_releases_owned_process(recorder, tmp_path):
    driver, _ = recorder
    process = driver.start_snap(str(tmp_path / "screen.mp4"))
    driver.stop_snap(process)
    driver.stop_snap(process)
    assert process.events == ["ctrl_c", "wait"]
    assert not driver.screen._recordings


def test_timeout_kills_waits_and_reports_incomplete_video(recorder, tmp_path):
    driver, state = recorder
    state.hang = True
    process = driver.start_snap(str(tmp_path / "screen.mp4"))
    with pytest.raises(OperationError, match="did not stop gracefully") as error:
        driver.stop_snap(process, timeout=0.1)
    assert process.events == ["ctrl_c", "wait", "kill", "wait"]
    assert "Recording started" in str(error.value)
    assert "scrcpy log:" not in str(error.value)
    assert not process.path.with_suffix(".mp4.log").exists()
    assert not driver.screen._recordings


def test_start_failure_includes_scrcpy_log_and_releases_process(recorder, tmp_path):
    driver, state = recorder
    state.start_code = 1
    with pytest.raises(OperationError, match="encoder startup failed"):
        driver.start_snap(str(tmp_path / "screen.mp4"))
    assert not state.processes[0].events
    assert not driver.screen._recordings


def test_stop_reports_abnormal_exit_even_if_process_already_finished(recorder, tmp_path):
    driver, _ = recorder
    process = driver.start_snap(str(tmp_path / "screen.mp4"))
    process.returncode = 1
    process._writer.close()
    with pytest.raises(OperationError, match="exited with code 1"):
        driver.stop_snap(process)
    assert not process.events
    assert not driver.screen._recordings


def test_zero_exit_without_completion_is_not_reported_as_success(recorder, tmp_path):
    driver, state = recorder
    state.complete = False
    process = driver.start_snap(str(tmp_path / "screen.mp4"))
    with pytest.raises(OperationError, match="did not complete"):
        driver.stop_snap(process)


def test_recording_cleanup_does_not_hide_original_case_failure(recorder, tmp_path):
    driver, state = recorder
    state.hang = True
    with pytest.raises(RuntimeError, match="case failed"):
        with driver.recording(str(tmp_path / "screen.mp4"), timeout=0.1):
            raise RuntimeError("case failed")
    assert state.processes[0].killed
    assert not driver.screen._recordings


@pytest.mark.skipif(os.name != "nt", reason="Windows console signal")
def test_ctrl_c_helper_has_no_visible_console(monkeypatch):
    calls = []
    monkeypatch.setattr("exfw.aw.device.android.capabilities.screen.subprocess.run",
                        lambda *args, **kwargs: calls.append((args, kwargs)))
    ScreenCapability._interrupt(SimpleNamespace(pid=1234), timeout=5)
    assert calls[0][0][0][-3:] == ["-m", "console_ctrl", "1234"]
    assert calls[0][1]["creationflags"] == subprocess.CREATE_NO_WINDOW
    assert calls[0][1]["check"] is True
