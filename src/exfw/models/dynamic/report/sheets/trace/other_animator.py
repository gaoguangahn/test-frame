"""控制中心和多任务动效明细。"""
from ..detail import add_detail_sheet


class TraceOtherAnimatorSheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        add_detail_sheet(self.excel, {"15.trace其他动效详情页": [
            "SN", "Loop", "Case", "Scene", "Trace", "StartTime", "Operation",
            "VsyncFps", "JankTime", "FrameCounts", "Frames",
        ]}, sheets_data.get("detail", []), left_columns=("Frames",))
