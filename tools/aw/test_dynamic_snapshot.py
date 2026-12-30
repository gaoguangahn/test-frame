"""多节点快照使用原始批量 cat，只有有效数据进入日志文件。"""
from unittest.mock import Mock, call

import pytest
from adbutils import ShellReturn

from exfw.aw.device import AdbCommands
from exfw.models.dynamic.capture.logs.snapshot import collect_snapshot


def test_case_reads_three_batches_and_keeps_only_stdout(tmp_path):
    adb = Mock(spec=AdbCommands)
    mem = "cat /proc/meminfo /proc/vmstat /proc/pressure/memory /dev/memcg/memory.psi_health_info"
    io = (
        "cat /proc/iomeasure/io_fs_scatter /proc/iomeasure/io_blk_scatter"
        " /proc/iomeasure/io_blk_sched_scatter /proc/iomeasure/io_scsi_scatter"
        " /proc/iomeasure/io_scsi_sched_scatter /proc/iomeasure/io_pagecache"
    )
    error = "cat: /proc/pressure/memory: Permission denied"
    adb.shell_result.side_effect = [
        ShellReturn(mem, 0, output="MemFree: 42 kB\n"),
        ShellReturn(io, 0, stdout="Latency-fs\n", output="Latency-fs\n"),
        ShellReturn(mem, 1, stdout="MemFree: 40 kB\n", stderr=error, output="MemFree: 40 kB\n" + error),
    ]
    before, _ = collect_snapshot(adb, "proc_memory", tmp_path, "start")
    measure, _ = collect_snapshot(adb, "io_measure", tmp_path, "end")
    after, errors = collect_snapshot(adb, "proc_memory", tmp_path, "end")

    assert adb.method_calls == [
        call.shell_result(mem, timeout=5),
        call.shell_result(io, timeout=5),
        call.shell_result(mem, timeout=5),
    ]
    assert before.read_text(encoding="utf-8") == "MemFree: 42 kB\n"
    assert measure.read_text(encoding="utf-8") == "Latency-fs\n"
    assert after.read_text(encoding="utf-8") == "MemFree: 40 kB\n"
    assert errors == [error]


def test_failed_shell_v1_does_not_save_mixed_output(tmp_path):
    adb = Mock(spec=AdbCommands)
    adb.shell_result.return_value = ShellReturn("cat", 1, output="Latency-fs\ncat: Permission denied")
    with pytest.raises(RuntimeError, match="cat 退出码 1"):
        collect_snapshot(adb, "io_measure", tmp_path, "end")
    assert not (tmp_path / "io_measure.txt").exists()
    adb.shell_checked.assert_not_called()
