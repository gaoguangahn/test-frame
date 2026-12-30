from exfw.models.dynamic.report.metrics.log.adb_log import process_all_adb_log_data
from exfw.models.dynamic.report.metrics.log.io_stat import io_stat_summary
from exfw.models.dynamic.report.metrics.log.io_measure import io_measure_log, process_all_io_measure_data
from exfw.models.dynamic.report.metrics.log.memory import memory_misc_log, process_all_memory_data
from exfw.models.dynamic.report.metrics.log.radar import (
    app_animator_log, app_swipe_log, process_all_radar_data,
)
from exfw.models.dynamic.report.sheets.log.adb_log import AdbLogSheet
from exfw.models.dynamic.report.utils.excel_generator import ExcelGenerator


def test_radar_missing_metric_is_not_zero_jank():
    animation = {"result": {"parse_animation_jank": {"time": 23, "data": []}}}
    summary = process_all_radar_data([animation])["summary_data"]
    actions = {"total_start_exit": 3}
    assert app_animator_log(summary, actions)[5]["指标值"] == 0
    swipe = app_swipe_log(summary, 6)
    assert swipe[0]["指标值"] == 6
    assert all(row["指标值"] == "-" for row in swipe[1:])
    assert app_animator_log({}, actions)[5]["指标值"] == "-"

    fling = {"result": {"parse_fluency_fling_jank": {
        "time": 3600, "data": [{"Counts": [0, 2]}],
    }}}
    summary = process_all_radar_data([animation, fling])["summary_data"]
    swipe = app_swipe_log(summary, 6)
    assert swipe[1]["指标值"] == 2000
    assert swipe[5]["指标数值"] == "2 / 6"


def test_radar_groups_activity_without_mutating_parsed_records():
    records = [
        {"Name": name, "Type": "OPEN", "Marks": [0, 50], "Counts": [2, 3]}
        for name in ("VRI-demo/.Entry@1", "demo/demo.Entry@2")
    ]
    metric = {"time": 10, "data": records}
    sheets = process_all_radar_data([{
        "serial": "A", "round": 2, "result": {"parse_animation_jank": metric},
    }])["sheets_data"]
    assert all(set(row) == {"Name", "Type", "Marks", "Counts"} for row in records)
    first, second = sheets["all_records"]
    assert first["Name"] == "VRI-demo/.Entry@1" and second["Name"] == "demo/demo.Entry@2"
    assert first["sn"] == "A" and first["loop"] == 2 and first["Count 1"] == 3
    assert sheets["animation_result"] == [{
        "Activity": "demo/demo.Entry", "Type": "OPEN", "Numbers": 2,
        "Number(0~50ms)": 4, "Number>50": 6,
    }]


def test_missing_layers_and_integer_jank_records_do_not_drop_memory_io():
    io = {"Latency-fs.read_cnt": None, "Latency-fs.read(>16ms)": None,
          "Latency-blk.read_cnt": 20, "Latency-blk.read(>16ms)": 0}
    memory = [{"data": {"/proc/meminfo.MemAvailable": value}} for value in (None, 0, 2048)]
    report = process_all_memory_data(memory, [], [{"data": {"type_jank": [46, 57]}}])
    measure = process_all_io_measure_data([{"data": io}])
    assert report["sheets_data"]["jank_data"][0]["Records"] == "46,57"
    summary = report["summary_data"]
    assert summary["jank_summary"] == 2
    assert memory_misc_log(summary)[0]["指标值"] == 1
    assert [row["指标值"] for row in io_measure_log(measure["summary_data"])] == ["-", 0, "-"]


def test_io_stat_uses_capture_stage_and_requires_two_samples_for_delta():
    first = {"serial": "A", "stage": "start", "log_name": "io_stat_end_123.txt",
             "data": {"Timestamp": 123, "R-sectors": "40", "W-sectors": None}}
    records, summary = io_stat_summary([first])
    assert records[0]["stage"] == "start"
    assert summary == []
    last = {"serial": "A", "stage": "end", "data": {"Timestamp": 456, "R-sectors": "40"}}
    _, summary = io_stat_summary([last, first])
    assert summary[0]["R-sectors"] == 0
    assert summary[0]["W-sectors"] is None


def test_adb_sheet_distinguishes_absent_log_from_empty_event_list():
    for logs, expected in (([], "-"), ([{"data": {"startup_res": [], "kill_res": []}}], 0)):
        excel = ExcelGenerator("unused.xlsx")
        AdbLogSheet(excel).generate_all(process_all_adb_log_data(logs)["sheets_data"])
        assert excel.wb["15.自启清理汇总"]["A2"].value == expected
