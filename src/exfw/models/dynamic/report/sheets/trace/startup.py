"""启动详情和各维度的统计页。"""

from ...metrics.trace.groups import RESPONSE_BANDS
from ...metrics.trace.thread_states import THREAD_STATE_COLUMNS
from ..detail import add_detail_sheet


class TraceStartupSheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        if not sheets_data.get("detail"):
            print("没有启动数据，跳过报表生成")
            return

        add_detail_sheet(self.excel, {"1.trace启动响应&耗时详情页": [
            "SN", "Loop", "Case", "Trace", "Scene", "Package", "Activity", "StartType",
            "ResponseTime", "SpendTime", *THREAD_STATE_COLUMNS,
        ]}, sheets_data["detail"], decimal_columns=THREAD_STATE_COLUMNS)

        package_columns = ["Package", "Application", "Average", "Standard", "Max", "Min"]
        add_detail_sheet(self.excel, {"2.trace启动响应汇总页": [
            *package_columns,
            *(f"Number({label})" for _, _, label, _, _ in RESPONSE_BANDS),
            "Numbers", "Top Values",
        ]}, sheets_data["response_summary"], left_columns=("Top Values",))

        activity_columns = ["Application", "Package", "Activity"]
        metrics = ["statistics", "SpendTime", *THREAD_STATE_COLUMNS]
        add_detail_sheet(self.excel, {"3.trace启动耗时汇总页": [
            *activity_columns, *metrics,
        ]}, sheets_data["spend_summary"], merge_cols=[1, 2, 3], decimal_columns=THREAD_STATE_COLUMNS)
        add_detail_sheet(self.excel, {"3.1.trace启动耗时(启动类型)汇总页": [
            *activity_columns, "StartType", *metrics,
        ]}, sheets_data["spend_type_summary"], merge_cols=[1, 2, 3, 4], decimal_columns=THREAD_STATE_COLUMNS)

        add_detail_sheet(self.excel, {"4.trace启动耗时(package)汇总页": [
            *package_columns, "Numbers", "Top Values",
        ]}, sheets_data["spend_package_summary"], left_columns=("Top Values",))
