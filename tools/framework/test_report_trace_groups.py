"""Trace 详情、分组和第 0 页的样本范围与单位。"""
import pytest

from exfw.models.dynamic.report.metrics.trace.animator import launch_animator_trace, process_all_animator_data
from exfw.models.dynamic.report.metrics.trace.click import click_transition_trace, process_all_click_data
from exfw.models.dynamic.report.metrics.trace.keyboard import keyboard_animator_trace, process_all_keyboard_data
from exfw.models.dynamic.report.metrics.trace.startup import (
    process_all_startup_data,
    startup_response_trace,
    startup_spend_trace,
)
from exfw.models.dynamic.report.metrics.trace.thread_states import click_misc_trace, startup_misc_trace
from exfw.models.dynamic.report.sheets.trace.click import TraceAppClickSheet
from exfw.models.dynamic.report.sheets.trace.startup import TraceStartupSheet
from exfw.models.dynamic.report.utils.excel_generator import ExcelGenerator


def test_optional_animations_share_frame_bands_but_keep_their_own_counts():
    samples = [{"animation_frames": [33, 34, 50, 84, 134]}, {"animation_frames": []}]
    launcher = launch_animator_trace(3600, process_all_animator_data(samples, [])["summary_data"])
    keyboard = keyboard_animator_trace(3600, process_all_keyboard_data(samples)["summary_data"])

    # 启退按有帧的动效计数，输入法按全部唤起计数。
    for rows in (launcher, keyboard):
        assert [row["指标值"] for row in rows[1:5]] == [4000, 1000, 1000, 2000]
    assert launcher[5]["指标数值"] == "4 / 1"
    assert keyboard[5]["指标数值"] == "4 / 2"


def test_start_response_uses_the_same_boundaries_as_summary():
    samples = [{"startup_type": "cold", "response_time": v} for v in (0, 155, 245, 390)]
    result = process_all_startup_data(samples, {})
    package, = result["sheets_data"]["response_summary"]
    assert package["Numbers"] == 4
    assert [package[key] for key in ("Number(155~245ms)", "Number(245~390ms)", "Number(>=390ms)")] == [1, 1, 1]
    summary = startup_response_trace(result["summary_data"])
    assert [row["指标数值"] for row in summary[-3:]] == ["1 / 4"] * 3


def test_partial_startup_and_unknown_type_keep_independent_samples():
    result = process_all_startup_data([
        {"startup_type": "warm", "response_time": 0, "spend_time": None},
        {"startup_type": "cold", "response_time": None, "spend_time": 510},
        {"startup_type": "unknown", "response_time": 390, "spend_time": 600},
    ], {})
    sheets = result["sheets_data"]
    assert len(sheets["detail"]) == 3
    assert sheets["response_summary"][0]["Average"] == 195
    assert sheets["spend_package_summary"][0]["Average"] == 555
    assert [r["SpendTime"] for r in sheets["spend_summary"]] == [
        r["SpendTime"] for r in sheets["spend_type_summary"] if r["StartType"] == "all"
    ]
    summary = result["summary_data"]
    assert [r["指标值"] for r in startup_response_trace(summary)[:3]] == [1, 0, 0]
    assert [r["指标值"] for r in startup_spend_trace(summary)[:2]] == [1, 510]


def test_click_groups_keep_case_identity_and_use_sample_standard_deviation():
    result = process_all_click_data([
        {"case": "A", "startup_type": "cold", "response_time": 100},
        {"case": "A", "startup_type": "cold", "response_time": 200},
        {"case": "B", "startup_type": "unknown", "response_time": 900},
    ])
    summary = result["sheets_data"]["summary"]
    assert [(r["Case"], r["dur"]) for r in summary if r["statistics"] == "Std"] == [("A", 70.71), ("B", 0)]
    rows = click_transition_trace(result["summary_data"])
    assert [row["指标值"] for row in rows[:2]] == [2, 150]
    assert rows[4]["指标值"] == "50.0/-/-"


@pytest.mark.parametrize("startup", [True, False])
def test_thread_ms_keep_precision_and_use_each_available_sample(startup):
    key = "thread_states" if startup else "thread_state"
    samples = [
        {"startup_type": "warm", "response_time": 0, "spend_time": 0, key: {"running_dur_ns": 521975}},
        {"startup_type": "unknown", "response_time": 50, "spend_time": 3, key: {"running_dur_ns": 538954}},
        {"startup_type": "warm", "response_time": 20, "spend_time": 5, key: {}},
    ]
    excel = ExcelGenerator(None)
    if startup:
        result = process_all_startup_data(samples, {})
        rows = startup_misc_trace(result["summary_data"])
        TraceStartupSheet(excel).generate_all(result["sheets_data"])
        detail = excel.wb["1.trace启动响应&耗时详情页"]
        groups = excel.wb["3.trace启动耗时汇总页"]
    else:
        result = process_all_click_data(samples)
        rows = click_misc_trace(result["summary_data"])
        TraceAppClickSheet(excel).generate_all(result["sheets_data"])
        detail = excel.wb["5.trace应用内点击响应详情页"]
        groups = excel.wb["6.trace应用内点击汇总页"]
    col = "K" if startup else "J"
    assert detail[f"{col}1"].value == "running_dur_ms"
    assert detail[f"{col}2"].value == 0.521975
    assert detail[f"{col}2"].number_format == "0.00"
    assert detail[f"{col}4"].value == "-"
    assert groups["F1"].value == "running_dur_ms"
    assert groups["F2"].value == 2 and groups["F2"].number_format != "0.00"
    assert groups["F3"].value == 0.53 and groups["F3"].number_format == "0.00"
    assert "(ms)" in rows[0]["测试指标"]
    assert rows[0]["指标值"] == "0.53/0.01"
    assert rows[1]["指标值"] == "-/-"
    excel.wb.close()
