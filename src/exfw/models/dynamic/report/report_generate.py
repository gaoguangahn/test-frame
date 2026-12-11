import json
import traceback
from pathlib import Path
from typing import Any

from .data.data_fetcher import ReportDataFetcher
from .data.report_dataset import NoReportData, build_report_dataset
from .bd_jank.archive import archive_jank_traces
from .bd_jank.selection import select_jank_cases
from .sheets import (
    LogAutoStartCleanSheet,
    LogIoStatSheet,
    LogMemoryIoSheet,
    LogRadarSheet,
    SummarySheet,
    TraceAppClickSheet,
    TraceStartupSheet,
)
from .sheets.log.data_analyse.adb_log import process_all_adb_log_data
from .sheets.log.data_analyse.io_stat import process_all_io_stat_data
from .sheets.log.data_analyse.memory_io import process_all_memory_io_data
from .sheets.log.data_analyse.radar import process_all_radar_data
from .sheets.trace.data_analyse.click_processor import process_all_click_data
from .sheets.trace.data_analyse.startup_processor import process_all_startup_data
from .utils.excel_generator import ExcelGenerator


class ReportGenerator:
    """测试报告生成器"""

    def __init__(self):
        self.current_file = Path(__file__).resolve()
        self.trace_data = {}
        self.test_info = {}

        self.log_data = {}
        self.summary_data = {}
        self.steps = {}
        self.app_map = {}

        self.session_data = {}
        self.report_tasks = []
        self.dataset = None
        self.data_fetcher = ReportDataFetcher()

    def get_task_id_from_session(self, session_data: dict[str, Any]) -> str | None:
        """从 session_result.json 中提取动态任务 ID。"""

        return (
            session_data.get("extensions", {}).get("dynamic_model", {}).get("task_id")
        )

    def load_report_data(self, task_dir: str, serial=None, round=None, source="local"):
        """从结果父目录读取各设备会话，并按指定来源加载指标。"""

        self._load_app_map()
        self.dataset = build_report_dataset(
            runner_output_dir=task_dir,
            serial=serial,
            round=round,
            fetcher=self.data_fetcher,
            source=source,
        )
        self._apply_dataset()

    def _apply_dataset(self) -> None:
        """将 ReportDataset 应用到现有 sheet 生成流程使用的字段。"""

        if self.dataset is None:
            raise RuntimeError("ReportDataset 尚未构造，请先调用 load_report_data()。")

        self.case_results = self.dataset.case_results
        self.test_info = self.dataset.test_info
        self.trace_data = self.dataset.trace_data
        self.log_data = self.dataset.log_data

        self.summary_data = {}

    def _load_app_map(self) -> None:
        """加载应用包名映射配置。"""

        report_dir = Path(__file__).resolve().parent
        app_map_path = report_dir / "configs" / "app_map.json"

        with app_map_path.open("r", encoding="utf-8") as file:
            self.app_map = json.load(file)

    def generate_report(self, output_file):
        """生成测试报告"""

        self.excel = ExcelGenerator(output_file)

        # 1. trace启动指标。
        try:
            trace_startup_data = process_all_startup_data(
                self.trace_data.get("startup_transition", []),
                self.app_map,
                self.test_info,
            )
            TraceStartupSheet(self.excel).generate_all(
                trace_startup_data["sheets_data"]
            )
            self.summary_data.update(trace_startup_data.get("summary_data", {}))
        except Exception as error:
            print(f"❌ [Trace启动指标] 报表生成失败: {error}")
            traceback.print_exc()

        # 2. trace应用内点击响应指标。
        try:
            trace_click_data = process_all_click_data(
                self.trace_data.get("click_transition", []),
                self.test_info,
            )
            TraceAppClickSheet(self.excel).generate_all(trace_click_data["sheets_data"])
            self.summary_data.update(trace_click_data.get("summary_data", {}))
        except Exception as error:
            print(f"❌ [Trace应用内点击] 报表生成失败: {error}")
            traceback.print_exc()

        # 3. log性能雷达指标。
        try:
            log_radar_data = process_all_radar_data(
                self.log_data.get("parse_radar_log", [])
            )
            LogRadarSheet(self.excel).generate_all(log_radar_data["sheets_data"])
            self.summary_data.update(log_radar_data.get("summary_data", {}))
        except Exception as error:
            print(f"❌ [Log性能雷达] 报表生成失败: {error}")
            traceback.print_exc()

        # 4. log Memory 和 IO 指标。
        try:
            log_memory_io_data = process_all_memory_io_data(
                self.log_data.get("parse_io_measure"),
                self.log_data.get("parse_proc_memory"),
                self.log_data.get("parse_dumpsys_meminfo"),
                self.log_data.get("parse_jank_log"),
            )
            LogMemoryIoSheet(self.excel).generate_all(log_memory_io_data["sheets_data"])
            self.summary_data.update(log_memory_io_data.get("summary_data", {}))
        except Exception as error:
            print(f"❌ [Log Memory和IO] 报表生成失败: {error}")
            traceback.print_exc()

        # 5. IOStat 指标。
        try:
            log_io_stat_data = process_all_io_stat_data(
                self.log_data.get("parse_io_stat", [])
            )
            LogIoStatSheet(self.excel).generate_all(log_io_stat_data["sheets_data"])
            self.summary_data.update(log_io_stat_data.get("summary_data", {}))
        except Exception as error:
            print(f"❌ [Log IOStat] 报表生成失败: {error}")
            traceback.print_exc()

        # 6. 自启指标。
        try:
            log_auto_start_data = process_all_adb_log_data(
                self.log_data.get("parse_adb_log", [])
            )
            LogAutoStartCleanSheet(self.excel).generate_all(
                log_auto_start_data["sheets_data"]
            )
            self.summary_data.update(log_auto_start_data.get("summary_data", {}))
        except Exception as error:
            print(f"❌ [Log自启指标] 报表生成失败: {error}")
            traceback.print_exc()

        # 7. 结果汇总
        try:
            SummarySheet(self.excel).generate_all(self.summary_data, self.test_info)
        except Exception as error:
            print(f"❌ [结果汇总页] 报表生成失败: {error}")
            traceback.print_exc()

        self.excel.move_sheet_to_front("0.结果汇总")
        self.excel.save()

        if self.dataset is None:
            raise RuntimeError("报告数据尚未加载，无法归档 BD 卡顿 Trace。")
        selected = select_jank_cases(
            self.log_data.get("parse_radar_log", []), self.dataset.selected_round
        )
        archive_jank_traces(self.dataset.report_tasks, selected)


def generate_performance_report(
    task_dir: Path, output_file: Path, *, source: str = "local", serial=None, round=None,
    require_metrics: bool = False,
) -> Path:
    """从设备会话父目录生成 Excel，并按同一筛选范围归档卡顿 Trace。"""
    reporter = ReportGenerator()
    reporter.load_report_data(str(task_dir), serial=serial, round=round, source=source)
    if require_metrics and not (reporter.trace_data or reporter.log_data):
        raise NoReportData("本批次没有可用于性能报告的本地解析指标。")
    output_file.parent.mkdir(parents=True, exist_ok=True)
    reporter.generate_report(output_file)
    return output_file
