"""JLOG413 按键卡顿明细。"""
from ..detail import add_detail_sheet


class LogTypeJankSheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, jank_data):
        add_detail_sheet(self.excel, {"30.按键卡顿": ["sn", "loop", "Numbers", "Records"]}, jank_data)
