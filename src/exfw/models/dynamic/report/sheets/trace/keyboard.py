"""输入法弹出响应和动效明细。"""
from ...metrics.trace.frames import FRAME_BUCKETS
from ..detail import add_detail_sheet


class TraceKeyboardSheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        common = ["SN", "Loop", "Case", "Trace", "Scene", "Package", "AnimatorType"]
        add_detail_sheet(self.excel, {"13.trace输入法弹出响应页": [
            *common, "ResponseTime",
        ]}, sheets_data.get("response", []))
        add_detail_sheet(self.excel, {"14.trace输入法弹窗动效页": [
            *common, *(label for label, _, _ in FRAME_BUCKETS), "Numbers", "Frames",
        ]}, sheets_data.get("animation", []), left_columns=("Frames",))
