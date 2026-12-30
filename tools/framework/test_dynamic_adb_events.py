"""ADB 真实行格式与跨文件自启统计的离线回归。"""
from exfw.models.dynamic.analyse.engine import LogParser
from exfw.models.dynamic.analyse.engine.log.parsers.logcat.adb_log import parse_adb_events
from exfw.models.dynamic.analyse.engine.log.parsers.logcat.time_util import format_log_time
from exfw.models.dynamic.report.data.transform import route_log_data_by_metric
from exfw.models.dynamic.report.metrics.log.adb_log import process_all_adb_log_data


def _request(second, caller, allow=1, flag="11"):
    return (
        f"12-01 10:00:{second:02}.000  111  222 I AwareLog: AppStart: "
        f"req:R,alw:{allow}(U),flag:{flag},x,com.example,y,{caller} uid"
    )


def _start(second):
    return (
        f"12-01 10:00:{second:02}.000  777  888 I ActivityManager: "
        "Start proc 234:com.example/u0a62 for service {component}"
    )


def _kill(second):
    return (
        f"12-01 10:00:{second:02}.000  777  888 I ActivityManager: "
        "Killing 234:com.example/u0a62 (adj 940): iAware [idle(42)]"
    )


def _summary(*files):
    return process_all_adb_log_data(list(files))["sheets_data"]["start_cleanup"]


def test_adb_log_parses_structured_events_and_keeps_first_unused_request(tmp_path):
    path = tmp_path / "AdbLog.log"
    path.write_text("\n".join([
        _request(0, "denied", allow=0), _request(2, "second", flag="10"), _request(1, "first"),
        _start(3), _start(4), _start(5), _request(5, "same-time"), _kill(6),
    ]), encoding="utf-8")
    with LogParser(str(path)) as parser:
        result = parser.parse_adb_log()
    assert result.success and "merge_res" not in result.data
    first, second, third = result.data["startup_res"]
    assert [first["caller"], second["caller"]] == ["first", "second"]
    assert (first["request"], first["policy"]) == ("scheduleRestart", "用户允许")
    assert "caller" not in third and third["reason"] == "service"
    kill, = result.data["kill_res"]
    assert kill["reason"] == "iAware idle" and kill["process_name"] == "com.example"
    assert format_log_time(kill["timestamp"]) == "12-01 10:00:06.000"
    summary = _summary({"data": result.data})
    assert summary["cold_start_num"] == 2 and summary["warm_start_num"] == 1
    assert summary["total_start_num"] == 3 and summary["total_kill_num"] == 1


def test_iaware_and_frequent_events_are_confined_to_each_file():
    a = {"serial": "A", "round": 1, "data": parse_adb_events([_request(1, "callerA")])}
    b = {"serial": "B", "round": 1, "data": parse_adb_events([_request(4, "callerB"), _start(5)])}
    assert _summary(a, b)["start_reasons"][0]["caller"] == ["callerB"]

    files = [
        {"serial": serial, "round": n, "data": parse_adb_events([_start(n), _kill(n)])}
        for serial in ("A", "B") for n in (1, 2, 3)
    ]
    summary = _summary(*files)
    assert summary["total_start_num"] == summary["multi_start_num"] == 6
    assert summary["total_kill_num"] == summary["total_kill_num_repeat"] == 6
    assert summary["start_high_freq_segments"] == summary["high_freq_kill_segments"] == []

    one_file = parse_adb_events([_start(n) for n in range(5)])
    frequent, = _summary({"data": one_file})["start_high_freq_segments"]
    assert len(frequent["segments"][0]) == 5


def test_invalid_timestamp_does_not_supply_an_earlier_request():
    data = parse_adb_events([_request(1, "unknown").replace("12-01", "99-99"), _start(2)])
    assert "caller" not in data["startup_res"][0]


def test_old_adb_results_are_upgraded_per_file_without_duplicate_merge_rows():
    start, request = _start(5), _request(4, "from-B")
    old = {
        "kill_res": [_kill(6)], "startup_res": [start], "iaware_res": [request],
        "merge_res": [start, request],
    }
    rows = route_log_data_by_metric([
        {"success": True, "data": {"parse_adb_log": parse_adb_events([_request(1, "from-A")])}},
        {"success": True, "data": {"parse_adb_log": old}},
    ])["parse_adb_log"]
    summary = _summary(*rows)
    assert summary["total_start_num"] == summary["total_kill_num"] == 1
    assert summary["start_reasons"][0]["caller"] == ["from-B"]
    assert old["startup_res"] == [start]
