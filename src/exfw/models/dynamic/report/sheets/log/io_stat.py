"""IOStat 快照和设备统计。"""
from ..detail import add_detail_sheet


class LogIoStatSheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        add_detail_sheet(self.excel, {"13.IOStat": [
            "sn", "loop", "case", "stage",
            "Read-cnt", "Rmerge-cnt", "R-sectors", "Read-ms",
            "Write-cnt", "Wmerge-cnt", "W-sectors", "Write-ms",
            "inflat-IO", "IO-time", "IO-weighted-ms", "Discard-cnt",
            "discard-merge-cnt", "discard-sectors", "discard-ms", "flush-cnt", "flush-ms",
        ]}, sheets_data.get("stat_data", []))
        add_detail_sheet(self.excel, {"14.IOStat-SN": [
            "sn", "R-sectors", "W-sectors", "discard-sectors",
            "R-sectors-start", "R-sectors-end", "W-sectors-start", "W-sectors-end",
            "discard-sectors-start", "discard-sectors-end",
        ]}, sheets_data.get("stat_summary", []))
