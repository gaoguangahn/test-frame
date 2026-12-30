"""IOMeasure 各层延迟分布。"""
from ..detail import add_detail_sheet


_IO_COLUMNS = [
    "read_cnt", "write_cnt", "other_cnt", "all_cnt",
    "read(4~8ms)", "write(4~8ms)", "read(8~16ms)", "write(8~16ms)",
    "read(>16ms)", "write(>16ms)",
]


class LogIoMeasureSheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        add_detail_sheet(self.excel, {"12.IOMeasure": [
            "sn", "loop", "log_name",
            {"Latency-fs": _IO_COLUMNS}, {"Latency-blk": _IO_COLUMNS}, {"Latency-scsi": _IO_COLUMNS},
        ]}, sheets_data.get("measure_data", []))
