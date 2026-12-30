from openpyxl.styles import Alignment, Font

from ..utils.excel_generator import write_table


class SummarySheet:
    """绘制结果汇总页。"""

    def __init__(self, excel_handler):
        self.excel = excel_handler

    def generate_all(self, report_rows, header_info):
        titles = ["测试场景", "测试指标", "标准(S/A/B)", "指标值", "指标数值"]
        with self.excel.new_sheet("0.结果汇总", index=0) as ws:
            write_table(ws, titles, report_rows, merge_cols=[1], header_offset=1)
            self.insert_summary_line(ws, header_info, len(titles))
        print("0.结果汇总页 已生成")

    @staticmethod
    def insert_summary_line(ws, summary_dict, merge_cols):
        """在预留的首行展示批次和设备信息。"""
        if summary_dict is None:
            summary_text = ""
        else:
            # 第一行：原汇总信息（不包含devices）
            summary_items = []
            devices = summary_dict.get("devices", {})
            for k, v in summary_dict.items():
                if k != "devices":
                    summary_items.append(f"{k}: {v}")

            lines = [" | ".join(summary_items)]

            # 后面每个设备一行
            for sn, info in devices.items():
                model = info.get("model", "")
                brand = info.get("brand", "")
                system_version = info.get("system_version", "")
                mem_total = info.get("mem_total", "")
                storage_size = info.get("storage_size", "")
                lines.append(
                    f"{sn} | {brand} {model} | {system_version} | {mem_total} + {storage_size}"
                )

            summary_text = "\n".join(lines)

        cell = ws.cell(row=1, column=1, value=summary_text)
        cell.font = Font(name="等线", size=11, bold=True)
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

        ws.merge_cells(
            start_row=1,
            start_column=1,
            end_row=1,
            end_column=merge_cols,
        )

        # 根据换行数自动调整行高
        line_count = summary_text.count("\n") + 1
        ws.row_dimensions[1].height = line_count * 18
