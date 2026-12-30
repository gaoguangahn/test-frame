"""日志报告的计数、缺测、分档及原始快照展示。"""

from exfw.models.dynamic.report.metrics.log.adb_log import process_all_adb_log_data
from exfw.models.dynamic.report.metrics.log.events_log import startup_spend_log
from exfw.models.dynamic.report.metrics.log.io_stat import io_stat_log, process_all_io_stat_data
from exfw.models.dynamic.report.metrics.log.jank_log import keyboard_jank_log
from exfw.models.dynamic.report.metrics.log.memory import memory_misc_log, process_all_memory_data
from exfw.models.dynamic.report.metrics.log.radar import app_animator_log, app_swipe_log
from exfw.models.dynamic.report.sheets.log.adb_log import AdbLogSheet
from exfw.models.dynamic.report.sheets.log.io_stat import LogIoStatSheet
from exfw.models.dynamic.report.sheets.log.memory import LogMemorySheet
from exfw.models.dynamic.report.utils.excel_generator import ExcelGenerator


def test_adb_counts_stay_zero_but_percentages_require_a_denominator():
    data = {"startup_res": [], "kill_res": [], "cold_start_num": 1, "warm_start_num": 2}
    report = process_all_adb_log_data([{"data": data}])
    excel = ExcelGenerator("unused.xlsx")
    AdbLogSheet(excel).generate_all(report["sheets_data"])
    rows = list(excel.wb["15.自启清理汇总"].values)
    assert rows[1] == (0, 0, "-", 0, "-")
    assert rows[3][0] == "iAware允许拉起请求总次数"
    assert rows[4][:3] == (3, 1, 2)
    assert rows[9][:3] == (0, 0, "-")

    data["startup_res"].append({"process_name": "app", "reason": "service", "timestamp": 1})
    stats = process_all_adb_log_data([{"data": data}])["sheets_data"]["start_cleanup"]
    assert (stats["single_percent"], stats["multi_percent"]) == ("100.0%", "0.0%")


def test_snapshot_columns_keep_their_order_and_store_counts_as_numbers():
    raw = {
        "/proc/vmstat.compact_stall": "0",
        "/proc/vmstat.kswapd_high_wmark_hit_quickly": "16247",
        "/proc/vmstat.pgpgout": "1234567890123456",
        "/dev/memcg/memory.psi_health_info.ProtectLru": "001",
    }
    report = process_all_memory_data([{"data": raw}], [], [])
    excel = ExcelGenerator("unused.xlsx")
    LogMemorySheet(excel).generate_all(report["sheets_data"])
    memory = list(excel.wb["10.内存数据"].values)
    assert memory[1][19:22] == ("direct_reclaim", "compact_stall", "compact_success")
    assert memory[2][20] == 0 and memory[2][28] == 16247
    assert memory[2][25] == "1234567890123456" and memory[2][36] == "001"
    assert raw["/proc/vmstat.compact_stall"] == "0"

    io = process_all_io_stat_data([{"serial": "A", "data": {"R-sectors": "122"}}])
    LogIoStatSheet(excel).generate_all(io["sheets_data"])
    assert excel.wb["13.IOStat"]["G2"].value == 122


def test_log_summary_keeps_the_current_statistics_and_per_device_labels():
    memory = memory_misc_log({"proc_summary": {
        "MemFree": [None, 0, 2048],
        "workingset_refault_anon": [20, 22],
        "kswapd_high_wmark_hit_quickly": [16247, 16247],
    }})
    assert [row["指标值"] for row in memory] == ["-", 1, "-", "-", "-", "-", "-", 21, "-", 32494, "-"]
    io = io_stat_log({"io_stat_summary": [{"R-sectors": 7}, {"W-sectors": 0}, {"R-sectors": 11}]})
    assert [(r["指标值"], r["指标数值"]) for r in io] == [(9, "7/-/11"), (0, "-/0/-"), ("-", "-/-/-")]
    launch = startup_spend_log({"event_startup_values": [1500, 3000]})
    assert [r["指标值"] for r in launch] == [2, 2250, 750, 1, 0.5, 50, 0, 50]
    assert keyboard_jank_log(1800, {"jank_summary": 3})[1]["指标值"] == 6000


def test_radar_summary_preserves_overlapping_buckets_and_action_denominators():
    counts = {"duration_bucket_counts": [100, 1, 2, 3, 4]}
    animation = app_animator_log({
        "bd_animation_time": 3600,
        "bd_animation": {"HOME_TO_APP_ANIMATION": counts},
    }, {"total_start_exit": 20})
    assert [row["指标值"] for row in animation[:9]] == [20, 10000, 1000, 2000, 9000, 50, 5, 10, 45]
    swipe = app_swipe_log({"bd_fluency_time": 3600, "bd_fluency": counts}, 20)
    assert [row["指标值"] for row in swipe] == [20, 1000, 5000, 4000, 9000, 5, 25, 20, 45]
