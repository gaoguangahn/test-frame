from ..detail import add_detail_sheet


class LogRadarSheet:
    """性能雷达的源数据和分组统计。"""

    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, sheets_data):
        all_records = sheets_data.get("all_records", [])
        max_counts = sheets_data.get("max_counts", 0)
        fluency_result = sheets_data.get("fluency_result", [])
        fluency_marks = sheets_data.get("fluency_marks", [])
        animation_result = sheets_data.get("animation_result", [])
        animation_marks = sheets_data.get("animation_marks", [])

        raw_titles = {
            "7.源-BD数据": ["sn", "loop", "case", "Comment", "Name", "Type"]
            + [f"Count {i}" for i in range(max_counts)]
        }
        add_detail_sheet(self.excel, raw_titles, all_records)

        fluency_titles = {
            "8.FLUENCY整理": ["Activity", "Numbers"] + fluency_marks
        }
        add_detail_sheet(self.excel, fluency_titles, fluency_result)

        animation_titles = {
            "9.ANIMATOR整理": ["Activity", "Type", "Numbers"] + animation_marks
        }
        add_detail_sheet(self.excel, animation_titles, animation_result)
