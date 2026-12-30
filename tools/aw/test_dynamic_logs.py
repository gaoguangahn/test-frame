"""动态采集使用真实文件和本地子进程，设备命令由测试替代。"""
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from adbutils import ShellReturn

from exfw.aw.device import AdbCommands
from exfw.aw.device.errors import ShellCommandError
from exfw.models.dynamic.capture import service
from exfw.models.dynamic.capture.profile import CaptureProfile


def test_round_log_early_exit_and_normal_stop(tmp_path, monkeypatch):
    profile = CaptureProfile(round_start=["events_log", "adb_log"], round_end=["dumpsys_meminfo"],
                             case_start=[], case_end=[])
    capture = service.DynamicModelCaptureService(adb=AdbCommands("test"), profile=profile)
    directory = tmp_path / "round_001/logs"
    start = subprocess.Popen

    def local_process(args, **kwargs):
        if args[-1] == "events":
            proc = start([sys.executable, "-c", "import sys; sys.exit('device offline')"], **kwargs)
            proc.wait(timeout=10)
            return proc
        return start([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)

    monkeypatch.setattr(subprocess, "Popen", local_process)
    monkeypatch.setattr(AdbCommands, "shell_checked", lambda *a, **kw: "Free RAM: 100")
    capture.start_round_capture(logs_dir=directory)
    result = capture.stop_round_capture(root_dir=tmp_path)
    assert set(result) == {"logs", "traces", "errors"} and not result["traces"]
    [error] = result["errors"]
    assert error["name"] == "events_log" and "device offline" in error["error"]
    assert (directory / "EventsLog.log").read_bytes() == b""
    assert result["logs"] == [
        {"name": "dumpsys_meminfo", "stage": "collect", "path": "round_001/logs/DumpsysMeminfo.txt"},
        {"name": "adb_log", "stage": "stop", "path": "round_001/logs/AdbLog.log"},
    ]


def _capture_case(tmp_path, adb, *, before, after):
    profile = CaptureProfile(round_start=[], round_end=[], case_start=before, case_end=after)
    capture = service.DynamicModelCaptureService(adb=adb, profile=profile)
    capture._trace_collector = Mock()
    capture._trace_collector.completed_trace_records.return_value = ()
    directory = tmp_path / "logs"
    capture.prepare_case(logs_dir=directory)
    result, _ = capture.finish_case(
        logs_dir=directory, traces_dir=tmp_path / "traces", root_dir=tmp_path, time_context=None,
    )
    return result


def test_failed_snapshot_and_radar_reset_do_not_hide_good_nodes(tmp_path):
    adb = Mock(spec=AdbCommands)
    adb.shell_checked.side_effect = ShellCommandError("Permission denied")
    adb.shell_result.return_value = ShellReturn(
        "cat", 1, stdout="MemFree: 42 kB", stderr="cat: /proc/vmstat: Permission denied",
    )
    result = _capture_case(tmp_path, adb, before=["io_stat", "radar"],
                           after=["radar", "proc_memory", "io_measure"])
    assert [(item["name"], item["stage"]) for item in result["errors"]] == [
        ("io_stat", "start"), ("radar", "start"), ("io_measure", "start"), ("proc_memory", "end"),
    ]
    assert "/proc/vmstat" in result["errors"][-1]["error"]
    adb.shell_result.assert_called_once()
    assert all(call.args[0] != "dumpsys jank -sbd" for call in adb.shell_checked.call_args_list)
    assert result["logs"] == [{"name": "proc_memory", "stage": "end", "path": "logs/proc_memory_end.txt"}]
    assert (tmp_path / "logs/proc_memory_end.txt").read_text(encoding="utf-8") == "MemFree: 42 kB\n"


def test_io_window_is_per_case_and_memory_snapshots_are_independent(tmp_path):
    profile = CaptureProfile(round_start=[], round_end=[], case_start=["proc_memory"],
                             case_end=["io_measure", "proc_memory"])
    adb = Mock(spec=AdbCommands)
    adb.shell_checked.side_effect = [ShellCommandError("reset failed"), ""]
    values = ["mem A start", "mem A end", "mem B start", "IO B", "mem B end"]
    adb.shell_result.side_effect = [ShellReturn("cat", 0, output=value) for value in values]
    capture = service.DynamicModelCaptureService(adb=adb, profile=profile)
    capture._trace_collector = Mock()
    capture._trace_collector.completed_trace_records.return_value = ()

    for name in ("A", "B"):
        logs = tmp_path / name / "logs"
        capture.prepare_case(logs_dir=logs)
        assert adb.method_calls[-1] == call.shell_checked("echo 1 > /proc/iomeasure/reset")
        assert (logs / "proc_memory_start.txt").read_text().strip() == f"mem {name} start"
        assert not (logs / "io_measure.txt").exists()
        result, _ = capture.finish_case(
            logs_dir=logs, traces_dir=tmp_path / name / "traces", root_dir=tmp_path, time_context=None,
        )
        paths = [tmp_path / item["path"] for item in result["logs"]]
        assert [p.name for p in paths if p.name.startswith("proc_memory")] == [
            "proc_memory_start.txt", "proc_memory_end.txt",
        ]
        assert (logs / "proc_memory_start.txt").read_text().strip() == f"mem {name} start"
        assert (logs / "proc_memory_end.txt").read_text().strip() == f"mem {name} end"
        if name == "A":
            assert [err["name"] for err in result["errors"]] == ["io_measure"]
            assert not (logs / "io_measure.txt").exists()
            assert logs / "io_measure.txt" not in paths
        else:
            assert not result["errors"]
            assert (logs / "io_measure.txt").read_text().strip() == "IO B"
            assert logs / "io_measure.txt" in paths
    assert adb.shell_checked.call_count == 2
    assert adb.shell_result.call_count == 5


def test_radar_exports_only_a_fresh_file(tmp_path, monkeypatch):
    adb = Mock()
    stale = SimpleNamespace(size=10, mtime=1)
    adb.stat.side_effect = [stale, stale, SimpleNamespace(size=2, mtime=2)]
    adb.pull.side_effect = lambda source, dest: Path(dest).write_bytes(b"{}")
    monkeypatch.setattr("exfw.models.dynamic.capture.logs.radar.time.sleep", lambda seconds: None)
    result = _capture_case(tmp_path, adb, before=["radar"], after=["radar"])
    assert not result["errors"]
    assert adb.stat.call_count == 3
    [log] = result["logs"]
    assert log["stage"] == "end" and (tmp_path / log["path"]).read_bytes() == b"{}"


@pytest.mark.parametrize("names", [["events_log"], ["adb_log", "jank_log"], ["jank_log", "events_log", "adb_log"]])
def test_logcat_clears_once_before_all_configured_logs(tmp_path, names):
    adb = Mock(spec=AdbCommands)
    adb.start_process.return_value.poll.return_value = None
    profile = CaptureProfile(round_start=names, round_end=[], case_start=[], case_end=[])
    capture = service.DynamicModelCaptureService(adb=adb, profile=profile)
    for number in (1, 2):
        adb.reset_mock()
        capture.start_round_capture(logs_dir=tmp_path / str(number))
        assert adb.method_calls[0] == call.shell_checked("logcat -b all -c")
        adb.shell_checked.assert_called_once()
        result = capture.stop_round_capture(root_dir=tmp_path)
        assert not result["errors"]
        assert [row["name"] for row in result["logs"]] == list(reversed(names))


def test_failed_logcat_clear_does_not_start_stale_logs_or_skip_dmesg(tmp_path):
    adb = Mock(spec=AdbCommands)
    adb.shell_checked.side_effect = [ShellCommandError("clear failed"), ""]
    adb.start_process.return_value.poll.return_value = None
    profile = CaptureProfile(round_start=["events_log", "adb_log", "dmesg_log"], round_end=[],
                             case_start=[], case_end=[])
    capture = service.DynamicModelCaptureService(adb=adb, profile=profile)
    capture.start_round_capture(logs_dir=tmp_path)
    result = capture.stop_round_capture(root_dir=tmp_path)
    assert adb.shell_checked.call_args_list == [call("logcat -b all -c"), call("dmesg -c")]
    adb.start_process.assert_called_once()
    assert adb.start_process.call_args.args[0] == ["shell", "dmesg", "-w"]
    assert [row["name"] for row in result["errors"]] == ["events_log", "adb_log"]
    assert [row["path"] for row in result["logs"]] == ["DmesgLog.log"]


def test_two_beds_capture_the_same_filename_independently(tmp_path, monkeypatch):
    profile = CaptureProfile(round_start=["dmesg_log"], round_end=[], case_start=[], case_end=[])
    processes = {"SN-A": Mock(), "SN-B": Mock()}
    clears = []

    def spawn(args, *, stdout, stderr):
        _, selector, serial, *command = args
        assert selector == "-s" and command == ["shell", "dmesg", "-w"]
        stdout.write(serial.encode())
        processes[serial].poll.return_value = None
        return processes[serial]

    monkeypatch.setattr(subprocess, "Popen", spawn)
    monkeypatch.setattr(AdbCommands, "shell_checked", lambda adb, cmd: clears.append((adb.serial, cmd)))
    a = service.DynamicModelCaptureService(adb=AdbCommands("SN-A"), profile=profile)
    b = service.DynamicModelCaptureService(adb=AdbCommands("SN-B"), profile=profile)
    a.start_round_capture(logs_dir=tmp_path / "bed1/logs")
    b.start_round_capture(logs_dir=tmp_path / "bed2/logs")
    assert not b.stop_round_capture(root_dir=tmp_path / "bed2")["errors"]
    processes["SN-A"].terminate.assert_not_called()
    processes["SN-B"].terminate.assert_called_once()
    assert not a.stop_round_capture(root_dir=tmp_path / "bed1")["errors"]
    assert clears == [("SN-A", "dmesg -c"), ("SN-B", "dmesg -c")]
    assert (tmp_path / "bed1/logs/DmesgLog.log").read_bytes() == b"SN-A"
    assert (tmp_path / "bed2/logs/DmesgLog.log").read_bytes() == b"SN-B"
