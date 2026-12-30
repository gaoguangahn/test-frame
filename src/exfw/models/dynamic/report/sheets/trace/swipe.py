"""滑动帧明细和分组汇总。"""
from ..detail import add_detail_sheet


class TraceSwipeSheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        add_detail_sheet(self.excel, {"11.trace滑动详情页": [
            "SN", "Loop", "Case", "Trace", "Package", "Activity", "SwipeStart",
            "Off_avg_fps", "Off_Count", "Off_Jank",
        ]}, sheets_data.get("detail", []), left_columns=("Off_Jank",))
        add_detail_sheet(self.excel, {"12.trace滑动汇总页": [
            "Case", "Package", "Activity", "SlideNumbers",
            "Number(25~58ms)", "Number(58~84ms)", "Number(84~133ms)", "Number(>133ms)", "Top Values",
        ]}, sheets_data.get("summary", []), left_columns=("Top Values",))
