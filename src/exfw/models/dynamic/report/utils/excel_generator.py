"""动态报告的 Excel 工作表、表头、单元格格式和分组合并。"""

from contextlib import contextmanager

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill(fill_type="solid", fgColor="4682B4")
THIN_SIDE = Side(border_style="thin", color="000000")
ALL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)
TITLE_FONT = Font(name="等线", size=10, bold=True, color="FFFFFF")
DATA_FONT = Font(name="等线", size=10, color="000000")
CENTER = Alignment(horizontal="center", vertical="center")
LEFT = Alignment(horizontal="left", vertical="center")
MAX_COLUMN_WIDTH = 80


class TitleNode:
    """构建表头时计算每个分组的列数与层数。"""

    def __init__(self, name, children=()):
        self.name = name
        self.children = children
        self.width = sum(child.width for child in children) or 1
        self.depth = 1 + max((child.depth for child in children), default=0)


def _parse_titles(titles):
    nodes = []
    for item in titles:
        if isinstance(item, str):
            nodes.append(TitleNode(item))
        else:
            for name, children in item.items():
                nodes.append(TitleNode(name, _parse_titles(children)))
    return nodes


def _update_width(widths, col, value):
    """中文按双宽估算，长文本只限制显示宽度。"""
    if widths.get(col) == MAX_COLUMN_WIDTH:
        return
    width = 0
    for char in str(value):
        width += 2 if "\u4e00" <= char <= "\u9fff" else 0.9
        if width + 2 >= MAX_COLUMN_WIDTH:
            widths[col] = MAX_COLUMN_WIDTH
            return
    widths[col] = max(widths.get(col, 0), width + 2)


def _write_header(ws, titles, start, widths, left_columns):
    """按树形表头顺序确定数据列的完整路径，例如 Latency-fs.read_cnt。"""
    nodes = _parse_titles(titles)
    last = start + max((node.depth for node in nodes), default=0) - 1
    columns = []

    def write_level(group, row, parent=""):
        for node in group:
            col = len(columns) + 1
            path = f"{parent}.{node.name}" if parent else node.name
            alignment = LEFT if path in left_columns else CENTER
            cell = ws.cell(row, col, node.name)
            cell.font = TITLE_FONT
            cell.alignment = alignment
            cell.fill = HEADER_FILL
            cell.border = ALL_BORDER
            _update_width(widths, col, node.name)

            # 分组标题横向跨子列，叶子标题纵向补齐剩余表头行。
            end_row = row if node.children else last
            if node.width > 1 or end_row > row:
                ws.merge_cells(start_row=row, start_column=col, end_row=end_row, end_column=col + node.width - 1)
            if node.children:
                write_level(node.children, row + 1, path)
            else:
                columns.append((path, alignment))

    write_level(nodes, start)
    return columns, last + 1


def _merge_groups(ws, start, stop, cols):
    """按父列的连续分组限制子列合并范围。区间不含 stop。"""
    if not cols or stop - start < 2:
        return
    col = cols[0]
    first = start
    for row in range(start + 1, stop + 1):
        if row < stop and ws.cell(row, col).value == ws.cell(first, col).value:
            continue
        if row - first > 1:
            ws.merge_cells(start_row=first, end_row=row - 1, start_column=col, end_column=col)
            _merge_groups(ws, first, row, cols[1:])
        first = row


def write_table(ws, titles, data, *, merge_cols=(), header_offset=0, decimal_columns=(), left_columns=()):
    """绘制一张标准表。格式参数使用完整字段路径，合并列从 1 开始编号。"""
    widths = {}
    columns, start = _write_header(ws, titles, header_offset + 1, widths, left_columns)
    for row, record in enumerate(data, start):
        for col, (path, alignment) in enumerate(columns, 1):
            value = record.get(path)
            cell = ws.cell(row, col, "-" if value is None else value)
            cell.font = DATA_FONT
            cell.border = ALL_BORDER
            cell.alignment = alignment
            # 同列中的整数计数保持原样，浮点测量值只调整显示精度。
            if path in decimal_columns and isinstance(value, float):
                cell.number_format = "0.00"
                _update_width(widths, col, f"{value:.2f}")
            else:
                _update_width(widths, col, cell.value)

    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = width
    _merge_groups(ws, start, start + len(data), merge_cols)


class ExcelGenerator:
    """普通表和自定义布局共用工作表的创建与失败清理。"""

    def __init__(self, filename):
        self.filename = filename
        self.wb = openpyxl.Workbook()
        self.wb.remove(self.wb.active)

    @contextmanager
    def new_sheet(self, name, *, index=None):
        """绘制失败时只删除本次创建的表，交由调用方决定是否继续。"""
        ws = self.wb.create_sheet(name, index=index)
        try:
            yield ws
        except Exception:
            self.wb.remove(ws)
            raise

    def add_sheet(self, titles, data, *, merge_cols=(), header_offset=0, decimal_columns=(), left_columns=()):
        """根据 {表名: 表头} 创建并返回单张标准工作表。"""
        (name, columns), = titles.items()
        with self.new_sheet(name) as ws:
            write_table(
                ws, columns, data, merge_cols=merge_cols, header_offset=header_offset,
                decimal_columns=decimal_columns, left_columns=left_columns,
            )
            return ws

    def save(self):
        self.wb.save(self.filename)
