"""EventsLog 的源数据、分组和场景统计。只生成有数据的工作表。"""
from ...metrics.log.events_log import CLICK_THRESHOLDS, STARTUP_THRESHOLDS
from ..detail import add_detail_sheet


class EventsLogSheet:
    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        pages = (
            ("all_data", "16.EventsLog明细", [
                "SN", "Loop", "Case", "Time", "Package", "Activity", "Scene", "Type", "Trace", "Value",
            ], ()),
            ("organized_data", "17.EventsLog分组", [
                "Package", "Activity", "Scene", "Type", "Average", "Standard", "Number", "Values",
            ], ("Values",)),
            ("startup_data", "18.log启动耗时", [
                "Activity", "Application", "启动时长均值ms", "标准差", "最大值", "最小值",
                *(label for label, _, _ in STARTUP_THRESHOLDS), "启动总次数", "Top Values",
            ], ("Top Values",)),
            ("click_data", "19.log窗口响应", [
                "Activity", "应用内转场", "响应时延均值ms", "标准差", "最大值", "最小值",
                *(label for label, _, _ in CLICK_THRESHOLDS), "转场总次数", "Top Values",
            ], ("Top Values",)),
        )
        for key, name, columns, left_columns in pages:
            if sheets_data.get(key):
                add_detail_sheet(self.excel, {name: columns}, sheets_data[key], left_columns=left_columns)
