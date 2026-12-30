import sys
import traceback


def add_detail_sheet(excel, titles, data, **kwargs):
    """一组明细逐页写入，某页失败只丢弃该页，不跳过同组后续页。"""
    (name,) = titles
    try:
        excel.add_sheet(titles, data, **kwargs)
    except Exception:
        print(f"[{name}] 明细页绘制失败", file=sys.stderr)
        traceback.print_exc()
    else:
        print(f"{name} 已生成")
