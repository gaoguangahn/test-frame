import json
import sys
import traceback
from contextlib import nullcontext
from pathlib import Path

from ..result.parsed_store import PARSED_FILENAME
from .bd_jank.archive import archive_jank_traces
from .bd_jank.selection import select_jank_cases
from .data.dataset import NoReportData, ReportDataset, build_report_dataset
from .data.remote import ReportDataFetcher
from .metrics.log.adb_log import process_all_adb_log_data
from .metrics.log.events_log import process_all_events_log_data
from .metrics.log.io_measure import process_all_io_measure_data
from .metrics.log.io_stat import process_all_io_stat_data
from .metrics.log.memory import process_all_memory_data
from .metrics.log.radar import process_all_radar_data
from .metrics.summary import build_summary
from .metrics.trace.click import process_all_click_data
from .metrics.trace.startup import process_all_startup_data
from .sheets.log.adb_log import AdbLogSheet
from .sheets.log.events_log import EventsLogSheet
from .sheets.log.io_measure import LogIoMeasureSheet
from .sheets.log.io_stat import LogIoStatSheet
from .sheets.log.memory import LogMemorySheet
from .sheets.log.radar import LogRadarSheet
from .sheets.summary import SummarySheet
from .sheets.trace.click import TraceAppClickSheet
from .sheets.trace.startup import TraceStartupSheet
from .utils.excel_generator import ExcelGenerator


def _warn(message: str) -> None:
    print(message, file=sys.stderr)
    traceback.print_exc()


def _write_workbook(dataset: ReportDataset, output_file: Path) -> None:
    """按原顺序逐组计算、绘制，明细页失败时仍保留该组的汇总指标。"""
    excel = ExcelGenerator(output_file)
    summary_data = {}
    trace = dataset.trace_data
    log = dataset.log_data
    app_map_file = Path(__file__).resolve().parent / "configs" / "app_map.json"
    app_map = json.loads(app_map_file.read_text(encoding="utf-8"))

    def write_section(name, calculate, sheet, *args):
        try:
            metrics = calculate(*args)
            summary_data.update(metrics.get("summary_data", {}))
        except Exception:
            _warn(f"[{name}] 指标计算失败")
            return
        try:
            sheet(excel).generate_all(metrics["sheets_data"])
        except Exception:
            _warn(f"[{name}] 明细页绘制失败")

    write_section(
        "Trace启动指标", process_all_startup_data, TraceStartupSheet,
        trace.get("startup_transition", []), app_map, dataset.test_info,
    )
    write_section(
        "Trace应用内点击", process_all_click_data, TraceAppClickSheet,
        trace.get("click_transition", []), dataset.test_info,
    )
    write_section(
        "Log性能雷达", process_all_radar_data, LogRadarSheet,
        log.get("parse_radar_log", []),
    )
    write_section(
        "Log Memory", process_all_memory_data, LogMemorySheet,
        log.get("parse_proc_memory"), log.get("parse_dumpsys_meminfo"), log.get("parse_jank_log"),
    )
    write_section(
        "Log IOMeasure", process_all_io_measure_data, LogIoMeasureSheet,
        log.get("parse_io_measure"),
    )
    write_section(
        "Log IOStat", process_all_io_stat_data, LogIoStatSheet,
        log.get("parse_io_stat", []),
    )
    write_section(
        "Log自启指标", process_all_adb_log_data, AdbLogSheet,
        log.get("parse_adb_log", []),
    )
    if log.get("parse_events_log"):
        write_section(
            "EventsLog", process_all_events_log_data, EventsLogSheet,
            log["parse_events_log"], app_map, dataset.test_info,
        )

    try:
        rows, header = build_summary(summary_data, dataset.test_info)
    except Exception:
        _warn("[结果汇总页] 指标计算失败")
    else:
        try:
            SummarySheet(excel).generate_all(rows, header)
        except Exception:
            _warn("[结果汇总页] 绘制失败")
    excel.save()


def generate_performance_report(
    task_dir: Path, output_file: Path, *, source: str = "local", serial=None, round=None,
    require_metrics: bool = False, parsed_filename: str = PARSED_FILENAME,
) -> Path:
    """按指定明细生成 Excel。重解析的对照报告保留原批次的卡顿归档。"""
    with ReportDataFetcher() if source == "server" else nullcontext() as fetcher:
        dataset = build_report_dataset(
            runner_output_dir=str(task_dir), serial=serial, round=round,
            fetcher=fetcher, source=source, parsed_filename=parsed_filename,
        )
    if require_metrics and not (dataset.trace_data or dataset.log_data):
        raise NoReportData("本批次没有可用于性能报告的本地解析指标。")

    output_file.parent.mkdir(parents=True, exist_ok=True)
    _write_workbook(dataset, output_file)
    if parsed_filename != PARSED_FILENAME:
        return output_file

    try:
        selected = select_jank_cases(
            dataset.log_data.get("parse_radar_log", []), dataset.selected_round
        )
        archive_jank_traces(dataset.report_tasks, selected)
    except Exception:
        _warn(f"性能报告已保存至 {output_file}，BD 卡顿 Trace 归档失败")
    return output_file
