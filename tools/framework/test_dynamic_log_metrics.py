"""用原始日志片段区分零值、字段缺失、没有匹配项和读取失败。"""

import pytest

from exfw.models.dynamic.analyse.engine import LogParser


def test_io_measure_uses_only_observed_layers_and_bins(tmp_path):
    path = tmp_path / "io_measure.txt"
    path.write_text(
        "Latency[fs]:\nIO: invalid\n"
        "Latency[block]:\nIO[4]: 1/0/0 0/0/0 0/0/0 0/0/0 0/0/0 2/0/1\n"
        "IO[8]: 3/0/0\n",
        encoding="utf-8",
    )
    with LogParser(str(path)) as parser:
        result = parser.parse_io_measure()
    assert result.success
    assert result.data["Latency-fs.read_cnt"] is None
    assert result.data["Latency-scsi.read(>16ms)"] is None
    assert result.data["Latency-blk.read_cnt"] == 6
    assert result.data["Latency-blk.read(>16ms)"] == 2
    assert result.data["Latency-blk.write_cnt"] == 0
    assert result.data["Latency-blk.all_cnt"] == 7


def test_io_measure_keeps_data_when_only_one_node_failed(tmp_path):
    path = tmp_path / "io_measure.txt"
    error = "cat: /proc/iomeasure/io_fs_scatter: Permission denied\n"
    path.write_text(error, encoding="utf-8")
    with LogParser(str(path)) as parser:
        failed = parser.parse_io_measure()
        assert not failed.success and "Permission denied" in failed.error
        path.write_text(error + "Latency[block]:\nIO: 2/0/0\n", encoding="utf-8")
        partial = parser.parse_io_measure()
        assert partial.success and partial.data["Latency-blk.read_cnt"] == 2
        assert partial.data["Latency-fs.read_cnt"] is None


def test_proc_memory_missing_vmstat_keeps_pressure_and_psi(tmp_path):
    path = tmp_path / "proc_memory_end.txt"
    path.write_text(
        "MemFree: 0 kB\nMemAvailable: invalid\n"
        "some avg10=0.00 avg60=invalid\nfull avg10=0.45\n"
        "zswapd_wake_up: 8\n",
        encoding="utf-8",
    )
    with LogParser(str(path)) as parser:
        result = parser.parse_proc_memory()
    assert result.success
    assert result.data == {
        "/proc/meminfo.MemFree": 0,
        "/proc/meminfo.MemAvailable": None,
        "/proc/vmstat.direct_reclaim": None,
        "/proc/pressure/memory.some_avg10": 0.0,
        "/proc/pressure/memory.some_avg60": None,
        "/proc/pressure/memory.full_avg10": 0.45,
        "/dev/memcg/memory.psi_health_info.zswapd_wake_up": "8",
    }


@pytest.mark.parametrize("count", [0, 42])
def test_proc_memory_reclaim_counter_keeps_real_zero(tmp_path, count):
    path = tmp_path / "proc_memory_start.txt"
    path.write_text(f"allocstall_dma32 0\nallocstall_normal {count}\n", encoding="utf-8")
    with LogParser(str(path)) as parser:
        result = parser.parse_proc_memory()
    assert result.success
    assert result.data["/proc/vmstat.direct_reclaim"] == count


def test_io_stat_missing_timestamp_preserves_counters(tmp_path):
    path = tmp_path / "io_stat_start.txt"
    path.write_text("1 2 0 4 5 6 invalid 8 9 10 11 12 13 14 15 16 17\n", encoding="utf-8")
    with LogParser(str(path)) as parser:
        result = parser.parse_io_stat()
    assert result.success
    assert result.data["Timestamp"] is None
    assert result.data["R-sectors"] == "0"
    assert result.data["W-sectors"] is None
    assert result.data["discard-sectors"] == "14"


@pytest.mark.parametrize("method", [
    "parse_dumpsys_meminfo", "parse_proc_memory", "parse_io_measure", "parse_io_stat",
])
def test_no_matches_and_unreadable_snapshot_are_distinct(tmp_path, method):
    path = tmp_path / "snapshot_123.txt"
    with LogParser(str(path)) as parser:
        read = getattr(parser, method)
        missing = read()
        assert not missing.success and missing.error
        path.touch()
        empty = read()
        assert empty.success and empty.data == {}
