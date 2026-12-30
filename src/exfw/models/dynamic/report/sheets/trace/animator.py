"""启退动效。Launcher 和动效引擎分别导出明细及汇总。"""
from ...metrics.trace.frames import FRAME_BUCKETS
from ..detail import add_detail_sheet


class TraceAnimatorSheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        columns = ["Package", "Animation", "Scene", *(label for label, _, _ in FRAME_BUCKETS), "Numbers"]
        detail = ["SN", "Loop", "Case", "Trace", *columns, "Frames"]
        for source, detail_name, summary_name in (
            ("launcher", "5.trace启退launcher动效详情页", "6.trace启退launcher动效汇总页"),
            ("engine", "7.trace启退动效引擎详情页", "8.trace启退动效引擎汇总页"),
        ):
            add_detail_sheet(
                self.excel, {detail_name: detail}, sheets_data.get(f"{source}_detail", []), left_columns=("Frames",)
            )
            add_detail_sheet(self.excel, {summary_name: columns}, sheets_data.get(f"{source}_summary", []))
