"""EventsLog 的单条解析、时间窗归属和按有效样本汇总。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json

from openpyxl import load_workbook

from exfw.models.dynamic.analyse.engine import LogParser
from exfw.models.dynamic.analyse.profile import load_analysis_profile
from exfw.models.dynamic.analyse.service import AnalysisService
from exfw.models.dynamic.report.report_generate import generate_performance_report
from exfw.models.dynamic.result.models import capture_files
from exfw.models.dynamic.report.metrics.log.events_log import (
    click_transition_log, process_all_events_log_data, startup_spend_log,
)


def test_event_log_parses_duration_once_and_keeps_real_zero(tmp_path):
    path = tmp_path / "EventsLog.log"
    path.write_text(
        "01-01 00:00:00.000  3756  3950 I wm_activity_launch_time: [0,19,app/.Main,0]\n"
        "01-01 00:00:01.000  3756  3950 I wm_activity_launch_time: [0,19,app/.Bad,invalid]\n",
        encoding="utf-8",
    )
    with LogParser(str(path)) as parser:
        result = parser.parse_events_log()
        assert result.success and result.data == [
            {"log_time": 0, "Package": "app", "Activity": "app/.Main", "Value": 0}
        ]
        path.write_text("no launch records\n", encoding="utf-8")
        empty = parser.parse_events_log()
        assert empty.success and empty.data == []


def test_events_match_only_their_session_device_and_round_across_new_year():
    instant = datetime(2024, 1, 1).timestamp()
    scope = {"session_key": "run", "serial": "A", "round": 1}
    scopes = [{**scope, "session_key": "other"}, {**scope, "serial": "B"}, {**scope, "round": 2}, scope]
    info = {
        "case_records": [
            {**source, "started_at": instant - 2, "stopped_at": instant + 5,
             "case": f"case_{i}", "steps": [{"description": "step", "timestamp": instant}]}
            for i, source in enumerate(scopes)
        ],
        "trace_records": [
            {**source, "start_time": instant - 1, "end_time": instant + 1,
             "trace_name": f"AppLaunch{i}.pftrace"}
            for i, source in enumerate(scopes)
        ],
    }
    item = {"Package": "app", "Activity": "app/.Main", "Value": 0}
    log = {**scope, "round": "1", "data": [
        {**item, "log_time": 0}, {**item, "log_time": 3, "Value": 99},
    ]}
    result = process_all_events_log_data([log], {"app": "应用"}, info)
    matched, unmatched = result["sheets_data"]["all_data"]
    assert (matched["Case"], matched["Scene"], matched["Trace"]) == ("case_3", "step", "AppLaunch3.pftrace")
    assert matched["Time"] == "01-01 00:00:00.000"
    assert unmatched["Type"] == "unknown" and unmatched["Case"] == "case_3"
    assert result["sheets_data"]["startup_data"][0]["启动总次数"] == 1
    summary = result["summary_data"]
    assert summary["event_startup_values"] == [0]
    assert startup_spend_log(summary)[1]["指标值"] == 0
    assert click_transition_log(summary)[1]["指标值"] == "-"


def test_events_click_summary_uses_numeric_samples_and_existing_boundaries():
    scope = {"session_key": "run", "serial": "A", "round": 1}
    start = datetime(2023, 1, 1).timestamp()
    info = {"trace_records": [{
        **scope, "start_time": start, "end_time": start + 10,
        "trace_name": "AppClick1.pftrace", "description": "打开详情",
    }]}
    log = {**scope, "data": [
        {"Package": "app", "Activity": "app/.More", "Value": value, "log_time": i}
        for i, value in enumerate([155, 245, 390, None])
    ]}
    result = process_all_events_log_data([log], {}, info)
    click, = result["sheets_data"]["click_data"]
    assert click["应用内转场"] == "打开详情" and click["转场总次数"] == 3
    assert click["严重延迟次数（>=390ms）"] == 1
    click["Top Values"] = "display only"
    summary = click_transition_log(result["summary_data"])
    assert summary[0]["指标值"] == 3
    assert [row["指标数值"] for row in summary[-3:]] == ["1 / 3"] * 3


def test_events_profile_alone_enables_round_logs_through_excel(tmp_path):
    disabled = tmp_path / "disabled.yaml"
    disabled.write_text("trace: {}\nlog: {events_log: []}\n", encoding="utf-8")
    profile = load_analysis_profile(disabled)
    enabled = tmp_path / "profile.yaml"
    enabled.write_text("trace: {}\nlog: {events_log: [parse_events_log]}\n", encoding="utf-8")
    start = datetime(2023, 12, 21, 15).timestamp()
    # 同一设备两次独立运行，轮次和时间相同，场景不同。
    for source, kind, value in [("a", "AppLaunch", 62), ("b", "AppClick", 75)]:
        bed = tmp_path / source
        bed.mkdir()
        path = bed / "EventsLog.log"
        path.write_text(
            f"12-21 15:00:01.000  1  2 I wm_activity_launch_time: [0,9,app/.Main,{value}]\n",
            encoding="utf-8",
        )
        logs, _, _ = capture_files(bed, {"logs": [
            {"name": "events_log", "stage": "stop", "path": path.name},
        ]})
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert AnalysisService(pool, profile=profile).parse(logs, [], "Honor") == ([], [])
            service = AnalysisService(pool, profile=load_analysis_profile(enabled))
            results, _ = service.parse(logs, [], "Honor")
            assert results[0]["stage"] == "stop"
            assert service.parse(path, [], "Honor")[0][0]["data"] == results[0]["data"]
        trace = {"name": kind + "1.pftrace", "start_time": start, "end_time": start + 2}
        case = {
            "case_name": source, "started_at": start, "stopped_at": start + 3,
            "extensions": {"dynamic_model": {"capture": {"traces": [trace]}}},
        }
        session = {"devices": [{"name": "main", "serial": "same"}], "rounds": [{"round": 1, "cases": [case]}]}
        (bed / "session_result.json").write_text(json.dumps(session), encoding="utf-8")
        parsed = {"rounds": [{"round": 1, "round_logs": results}]}
        (bed / "parsed_results.json").write_text(json.dumps(parsed), encoding="utf-8")

    book = load_workbook(generate_performance_report(tmp_path, tmp_path / "report.xlsx"))
    detail = list(book["16.EventsLog明细"].values)[1:]
    assert [(row[2], row[7], row[9]) for row in detail] == [("a", "startApp", 62), ("b", "InApp", 75)]
    assert book["18.log启动耗时"]["C2"].value == 62
    assert book["19.log窗口响应"]["C2"].value == 75
    # 第一列按指标组合并，只有组内首行存有标题。
    summary = {}
    group = None
    for row in book["0.结果汇总"].values:
        group = row[0] or group
        summary[group, row[1]] = row[3]
    book.close()
    assert summary["应用启动耗时-log", "应用启动耗时平均值(ms)"] == 62
    assert summary["应用内点击响应-log", "新窗口响应平均值(ms)"] == 75
