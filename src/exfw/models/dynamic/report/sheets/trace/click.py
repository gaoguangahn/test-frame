"""应用内点击响应详情和分组统计页。"""

from ...metrics.trace.thread_states import THREAD_STATE_COLUMNS
from ..detail import add_detail_sheet


class TraceAppClickSheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        add_detail_sheet(self.excel, {"5.trace应用内点击响应详情页": [
            "SN", "Loop", "Case", "Trace", "Scene", "Package", "Activity", "Type", "dur",
            *THREAD_STATE_COLUMNS,
        ]}, sheets_data["detail"], decimal_columns=THREAD_STATE_COLUMNS)
        add_detail_sheet(self.excel, {"6.trace应用内点击汇总页": [
            "Case", "Package", "Activity", "statistics", "dur", *THREAD_STATE_COLUMNS,
        ]}, sheets_data["summary"], merge_cols=[1, 2, 3, 4], decimal_columns=THREAD_STATE_COLUMNS)
