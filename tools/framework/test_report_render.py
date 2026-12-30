"""离线校验动态模型报告的汇总口径、绘制和归档边界。"""
from io import StringIO
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from openpyxl import load_workbook

from exfw.models.dynamic.report import report_generate as report
from exfw.models.dynamic.report.data.dataset import ReportDataset
from exfw.models.dynamic.report.data.transform import route_trace_data_by_metric
from exfw.models.dynamic.result.execution_html import generate_execution_html
from exfw.models.dynamic.runner.terminal import Terminal


def test_execution_views_show_round_and_case_files_and_capture_errors(tmp_path):
    dynamic = {
        "capture": {
            "logs": [{"name": "proc_memory", "stage": "start", "path": "start.txt"}],
            "traces": [{"name": "good.pftrace", "path": "good.pftrace"}],
            "trace_intervals": [{"name": "discarded.pftrace"}],
            "errors": [
                {"name": "trace", "trace": "failed.pftrace", "stage": "collect", "error": "采集警告"},
                {"name": "capture", "stage": "save", "error": '<file> & "disk"'},
            ],
        },
        "analysis": {"status": "pending"},
        "upload": {"status": "failed", "error": "连接失败"},
    }
    case = {"case_name": "test_probe", "outcome": "passed", "extensions": {"dynamic_model": dynamic}}
    group = {"capture": {
        "logs": [{"name": "events_log", "stage": "stop", "path": "EventsLog.log"}],
        "traces": [], "errors": [{"name": "jank_log", "stage": "stop", "error": "提前退出"}],
    }}
    group["analysis"] = {"status": "partial", "failed": 1}
    session = {"rounds": [{"round": 1, "cases": [case], "extensions": {"dynamic_model": group}}],
               "extensions": {"dynamic_model": {"processing": {"capture_errors": 3}}}}
    (tmp_path / "main").mkdir()
    for name in ("start.txt", "good.pftrace", "discarded.pftrace", "EventsLog.log"):
        (tmp_path / "main" / name).touch()
    (tmp_path / "main/session_result.json").write_text(json.dumps(session), encoding="utf-8")
    (tmp_path / "task_result.json").write_text('{"tasks": [{"output_dir": "main"}]}', encoding="utf-8")

    html = generate_execution_html(tmp_path).read_text(encoding="utf-8")
    assert "capture / save：&lt;file&gt; &amp; &quot;disk&quot;" in html
    assert "<file>" not in html and "discarded.pftrace" not in html
    assert "failed.pftrace / collect：采集警告" in html and "上传：连接失败" in html
    assert "jank_log / stop：提前退出" in html and "2 项异常" in html
    assert '日志解析 <span class="badge partial">部分失败</span>（1 项异常）' in html
    assert 'href="main/start.txt"' in html and "proc_memory (start)" in html
    assert 'href="main/good.pftrace"' in html and 'href="main/EventsLog.log"' in html
    assert 'class="badge passed">通过' in html
    assert 'class="badge pending">未完成' in html

    stream = StringIO()
    terminal = Terminal([SimpleNamespace(main_serial="ABC")], stream)
    terminal.summary([dict(main_serial="ABC", status="completed", exit_code=0, output_dir="main")], tmp_path)
    summary = stream.getvalue()
    assert "设备 ABC" in summary and "采集异常 3 项" in summary and "session_result.json" in summary
    assert "第 1 轮  轮次日志  jank_log / stop  提前退出" in summary
    assert "第 1 轮  test_probe  failed.pftrace / collect" in summary
    assert "失败用例" not in summary


def test_execution_html_still_reads_saved_capture_failures(tmp_path):
    dynamic = {"capture": {"status": "completed", "save_error": '<file> & "disk"'}}
    case = {"case_name": "test_probe", "outcome": "passed", "extensions": {"dynamic_model": dynamic}}
    session = {"rounds": [{"round": 1, "cases": [case]}]}
    (tmp_path / "main").mkdir()
    (tmp_path / "main/session_result.json").write_text(json.dumps(session), encoding="utf-8")
    (tmp_path / "task_result.json").write_text('{"tasks": [{"output_dir": "main"}]}', encoding="utf-8")

    html = generate_execution_html(tmp_path).read_text(encoding="utf-8")
    assert "capture / save：&lt;file&gt; &amp; &quot;disk&quot;" in html
    assert 'class="badge disabled"' not in html
    assert "日志解析" not in html


def test_round_analysis_visible_even_without_local_log_links(tmp_path):
    rounds = [
        {"round": 1, "extensions": {"dynamic_model": {"analysis": {"status": "completed"}}}},
        {"round": 2, "extensions": {"dynamic_model": {"analysis": {"status": "failed", "error": "<disk>"}}}},
    ]
    (tmp_path / "main").mkdir()
    (tmp_path / "main/session_result.json").write_text(json.dumps({"rounds": rounds}), encoding="utf-8")
    (tmp_path / "task_result.json").write_text('{"tasks": [{"output_dir": "main"}]}', encoding="utf-8")

    html = generate_execution_html(tmp_path).read_text(encoding="utf-8")
    assert '第 1 轮 日志解析 <span class="badge completed">完成</span>' in html
    assert '第 2 轮 日志解析 <span class="badge failed">失败</span>' in html
    assert '&lt;disk&gt;' in html and '<disk>' not in html


@pytest.fixture
def output(monkeypatch, tmp_path):
    launch = {
        "serial": "A", "round": 1, "case": "test_probe", "trace_name": "probe_AppLaunch1",
        "new_package": "test.probe", "new_activity": "Details",
        "startup_type": "cold", "spend_time": 670, "response_time": 76,
    }
    animation = {
        "Name": "a/.b", "Type": "HOME_TO_APP_ANIMATION",
        "Counts": [2, 3, 4, 5], "Marks": [0, 50, 84, 134],
    }
    radar = {
        "serial": "A", "round": 1, "case": "test_probe",
        "result": {"parse_animation_jank": {"time": 3600, "data": [animation]}},
    }
    dataset = ReportDataset(
        case_results=[],
        test_info={"case_summary": {"pass_rate": 0.8}, "action_stats": {"total_start_exit": 11}},
        trace_data={"startup_transition": [launch, {**launch, "startup_type": "hot", "spend_time": 350}]},
        log_data={"parse_radar_log": [radar]},
    )
    monkeypatch.setattr(report, "build_report_dataset", Mock(return_value=dataset))
    monkeypatch.setattr(report, "archive_jank_traces", Mock())
    return tmp_path / "performance_report.xlsx"


def test_independent_startup_values_and_real_zeros_reach_excel(output):
    dataset = report.build_report_dataset.return_value
    base = dataset.trace_data["startup_transition"][0]
    dataset.trace_data["startup_transition"] = [
        {**base, "response_time": None, "spend_time": 510},
        {**base, "response_time": 0, "spend_time": 600, "thread_states": {"running_dur_ns": 0}},
        {**base, "response_time": 40, "spend_time": -1},
    ]
    report.generate_performance_report(output.parent, output)
    book = load_workbook(output)
    detail = book["1.trace启动响应&耗时详情页"]
    assert [detail[cell].value for cell in ("I2", "J2", "K2", "I3", "K3", "J4")] == [
        "-", 510, "-", 0, 0, "-",
    ]
    summary = book["0.结果汇总"]
    assert summary["D4"].value == 20 and summary["D11"].value == 555
    assert summary["D13"].value == "555.0/-/-"


def test_camera_photo_requires_response_including_zero():
    rows = route_trace_data_by_metric([{
        "metric": "startup_transition", "trace_name": "probe_CameraPhoto1.pftrace",
        "success": True, "data": [
            {"response_time": None, "spend_time": 600},
            {"response_time": 0, "spend_time": None},
        ],
    }])
    assert list(rows) == ["click_transition"]
    click, = rows["click_transition"]
    assert click["response_time"] == 0


def test_sheet_alignment_is_explicit_and_width_limit_keeps_full_values():
    excel = report.ExcelGenerator(None)
    text = ", ".join(map(str, range(100)))
    ws = excel.add_sheet(
        {"样本": ["Frames", "明细"]}, [{"Frames": 3, "明细": text}], left_columns=("明细",),
    )
    assert ws is excel.wb["样本"]
    assert ws["A1"].alignment.horizontal == ws["A2"].alignment.horizontal == "center"
    assert ws["B1"].alignment.horizontal == ws["B2"].alignment.horizontal == "left"
    assert ws.column_dimensions["A"].width < 80
    assert ws.column_dimensions["B"].width == 80 and ws["B2"].value == text


def test_nested_columns_use_full_paths_and_merge_uneven_headers():
    excel = report.ExcelGenerator(None)
    ws = excel.add_sheet(
        {"IO": ["SN", {"读": [{"耗时": ["值", "次数"]}]}, {"写": ["值"]}]},
        [{"SN": "A", "读.耗时.值": 0, "读.耗时.次数": 1, "写.值": "记录"}],
        left_columns=("写.值",),
    )
    assert {str(group) for group in ws.merged_cells.ranges} == {"A1:A3", "B1:C1", "B2:C2", "D2:D3"}
    assert [cell.value for cell in ws[4]] == ["A", 0, 1, "记录"]
    assert ws["B4"].alignment.horizontal == "center"
    assert ws["D2"].alignment.horizontal == ws["D4"].alignment.horizontal == "left"


@pytest.mark.parametrize("fail_detail", [False, True])
def test_summary_survives_detail_failure(output, fail_detail, capsys):
    if fail_detail:
        # 第二条明细写入时触发 openpyxl 非法字符异常，其他页面不使用该字段。
        report.build_report_dataset.return_value.trace_data["startup_transition"][1]["trace_name"] = "bad\x01"
    report.generate_performance_report(output.parent, output)
    errors = capsys.readouterr().err
    if fail_detail:
        assert "明细页绘制失败" in errors
    else:
        assert not errors

    book = load_workbook(output)
    assert book.sheetnames[0] == "0.结果汇总"
    assert ("1.trace启动响应&耗时详情页" in book.sheetnames) is not fail_detail
    assert book["2.trace启动响应汇总页"]["K2"].alignment.horizontal == "left"
    assert "9.ANIMATOR整理" in book.sheetnames
    summary = book.worksheets[0]
    assert "通过率: 80.0%" in summary["A1"].value
    assert "A1:E1" in summary.merged_cells
    assert summary["D11"].value == 510
    assert summary["E12"].value == "1/0/1"
    assert summary["D27"].value == 12000
    assert summary["D31"].value == 109.09
    assert summary["E31"].value == "12 / 11"


def test_failed_calculation_keeps_other_metrics(output, monkeypatch, capsys):
    monkeypatch.setattr(report, "process_all_startup_data", Mock(side_effect=ValueError("metric")))
    report.generate_performance_report(output.parent, output)
    assert "[Trace启动指标] 指标计算失败" in capsys.readouterr().err
    book = load_workbook(output)
    assert "1.trace启动响应&耗时详情页" not in book.sheetnames
    assert book["0.结果汇总"]["E31"].value == "12 / 11"


def test_summary_header_failure_keeps_detail_pages(output, capsys):
    report.build_report_dataset.return_value.test_info["devices"] = {"A": {"model": "bad\x01"}}
    report.generate_performance_report(output.parent, output)
    assert "[结果汇总页] 绘制失败" in capsys.readouterr().err
    book = load_workbook(output)
    assert "0.结果汇总" not in book.sheetnames
    assert "1.trace启动响应&耗时详情页" in book.sheetnames


def test_partial_custom_sheet_is_discarded(output, capsys):
    event = {"process_name": "bad\x01", "reason": "service", "timestamp": 1}
    report.build_report_dataset.return_value.log_data["parse_adb_log"] = [
        {"data": {"startup_res": [event], "kill_res": []}},
    ]
    report.generate_performance_report(output.parent, output)
    assert "明细页绘制失败" in capsys.readouterr().err
    book = load_workbook(output)
    assert "15.自启清理汇总" not in book.sheetnames
    assert book["0.结果汇总"]["D11"].value == 510


def test_archive_failure_keeps_saved_workbook(output, monkeypatch, capsys):
    monkeypatch.setattr(report, "archive_jank_traces", Mock(side_effect=OSError("archive")))
    assert report.generate_performance_report(output.parent, output) == output
    assert "BD 卡顿 Trace 归档失败" in capsys.readouterr().err
    assert load_workbook(output).sheetnames[0] == "0.结果汇总"


def test_save_failure_stops_before_archive(output, monkeypatch):
    archive = Mock()
    monkeypatch.setattr(report, "archive_jank_traces", archive)
    monkeypatch.setattr(report.ExcelGenerator, "save", Mock(side_effect=OSError("save")))
    with pytest.raises(OSError, match="save"):
        report.generate_performance_report(output.parent, output)
    archive.assert_not_called()
