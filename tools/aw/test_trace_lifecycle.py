"""复现设备端 Perfetto 启停结果，不连接手机。"""

from pathlib import Path
from unittest.mock import Mock

import pytest

from exfw.aw.trace import collector, utils


@pytest.fixture
def device(monkeypatch):
    device = Mock()
    monkeypatch.setattr(collector.adbutils.adb, "device", lambda serial: device)
    return device


@pytest.fixture
def capture(monkeypatch, device):
    monkeypatch.setattr(collector, "setup_trace_environment", lambda serial: None)
    monkeypatch.setattr(utils, "time", Mock())
    return collector.TraceCollector(), device.shell


def test_normal_capture_retains_success_and_acknowledges_only_the_saved_snapshot(capture):
    tracer, shell = capture
    shell.side_effect = ["101", "active", "exited", "102", "exited"]
    with tracer.collect("a", "first", description="滑动") as path:
        assert tracer.get_active_trace_pid("a") == 101
    assert shell.call_count == 3  # 启动，核对并发送 TERM，确认进程已退出。
    saved = tracer.completed_trace_records("a")
    assert saved[0].trace_path == path and saved[0].error is None
    assert saved[0].duration_seconds is not None and not tracer.is_trace_active("a")
    second = tracer.start_trace("a", "second")
    assert tracer.stop_trace("a") == second
    tracer.acknowledge_trace_records("a", saved)
    assert [r.trace_path for r in tracer.completed_trace_records("a")] == [second]


def test_failed_start_is_visible_without_an_invented_pid(capture):
    tracer, shell = capture
    shell.side_effect = TimeoutError("offline")
    with pytest.raises(RuntimeError, match="启动失败"):
        with tracer.collect("a", "first"):
            pytest.fail("启动失败不应进入采集块")
    record, = tracer.completed_trace_records("a")
    assert record.perfetto_pid is None and "offline" in record.error
    assert not tracer.is_trace_active("a")


def test_forced_exit_releases_device_but_does_not_count_as_success(capture):
    tracer, shell = capture
    shell.side_effect = ["101", *(["active"] * 7), "exited", "102", "exited"]
    with tracer.collect("a", "first"):
        pass
    record, = tracer.completed_trace_records("a")
    assert "强制停止" in record.error and not tracer.is_trace_active("a")
    assert any("kill -KILL" in call.args[0] for call in shell.call_args_list)
    with tracer.collect("a", "next"):
        pass
    assert tracer.completed_trace_records("a")[-1].error is None


@pytest.mark.parametrize("failure", ["unknown", TimeoutError("offline"), "active"])
def test_unresolved_stop_blocks_destructive_actions_and_recovers_once(capture, device, failure):
    tracer, shell = capture
    # 进程一直存活、状态不可读和设备断连都需要等到下次确认退出。
    shell.side_effect = ["101", *([failure] * 8 if failure == "active" else [failure])]
    with tracer.collect("a", "first") as path:
        pass
    record, = tracer.completed_trace_records("a")
    assert record.error and record.end_time is None and tracer.is_trace_active("a")
    before = shell.call_count
    assert not tracer.clean_device_traces("a")
    assert not tracer.delete_trace("a", path)
    assert tracer.pull_trace_directory("a", Path("unused")) is None
    assert shell.call_count == before
    device.shell2.assert_not_called()
    tracer.acknowledge_trace_records("a", (record,))
    shell.side_effect = ["unknown", "exited"]
    assert not tracer.recover_trace("a")
    assert tracer.recover_trace("a") and not tracer.is_trace_active("a")
    assert tracer.completed_trace_records("a") == ()


@pytest.mark.parametrize("returncode, output", [
    (0, "notice"), (1, "rm: permission denied"), (2, ""),
])
def test_trace_cleanup_checks_exit_code_and_preserves_path_quoting(device, returncode, output, caplog):
    tracer = collector.TraceCollector()
    device.shell2.return_value = Mock(returncode=returncode, output=output)
    path = f"{utils.PHONE_TRACE_DIR}/app launch.pftrace"
    assert tracer.clean_device_traces("a") is (returncode == 0)
    assert tracer.delete_trace("a", path) is (returncode == 0)
    assert [call.args[0] for call in device.shell2.call_args_list] == [
        f"rm -f {utils.PHONE_TRACE_DIR}/*.pftrace", f"rm -f '{path}'",
    ]
    if returncode:
        assert "Trace 目录清理失败" in caplog.text and "Trace 文件删除失败" in caplog.text
        assert f"exited with {returncode}: {output}" in caplog.text


@pytest.mark.parametrize("delete_on_error", [True, False])
def test_business_error_only_applies_policy_to_current_trace(capture, device, delete_on_error):
    tracer, shell = capture
    shell.side_effect = ["101", "exited", "102", "exited"]
    with tracer.collect("a", "first"):
        pass
    device.shell2.side_effect = TimeoutError("offline")
    with pytest.raises(ValueError, match="business error"):
        with tracer.collect("a", "second", delete_on_error=delete_on_error):
            raise ValueError("business error")
    first, second = tracer.completed_trace_records("a")
    assert not first.discarded and second.discarded is delete_on_error
    if delete_on_error:
        device.shell2.assert_called_once_with(f"rm -f {second.trace_path}", timeout=10)
    else:
        device.shell2.assert_not_called()
    assert not tracer.clean_device_traces("a")


def test_reused_pid_is_checked_again_before_retry(capture):
    tracer, shell = capture
    shell.side_effect = ["101", "active", "active", "replaced"]
    path = tracer.start_trace("a", "first")
    assert tracer.stop_trace("a") is None
    record, = tracer.completed_trace_records("a")
    assert "不属于" in record.error and not tracer.is_trace_active("a")
    for call in shell.call_args_list[1:]:
        cmd = call.args[0]
        if "kill -0" not in cmd:
            assert cmd.index("/proc/101/cmdline") < cmd.index(path) < cmd.index("kill -")


def test_late_cleanup_is_scoped_to_one_device(capture):
    tracer, shell = capture
    shell.side_effect = ["101", "102", "exited", "exited"]
    tracer.start_trace("a", "left-open")
    other = tracer.start_trace("b", "other")
    assert tracer.recover_trace("a") and tracer.recover_trace("a")
    record, = tracer.completed_trace_records("a")
    assert record.error and tracer.get_active_trace_pid("b") == 102
    assert tracer.stop_trace("b") == other


def test_business_error_survives_unconfirmed_stop(capture):
    tracer, shell = capture
    shell.side_effect = ["101", TimeoutError("offline")]
    with pytest.raises(ValueError, match="business error"):
        with tracer.collect("a", "first"):
            raise ValueError("business error")
    assert tracer.is_trace_active("a")
    assert shell.call_count == 2
    assert "offline" in tracer.completed_trace_records("a")[0].error
