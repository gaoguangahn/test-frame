"""输入法弹出响应与动效。"""

from ..rows import summary_row
from ..statistics import avg_and_std, range_percent
from .context import build_trace_record_index, lookup_trace_description
from .frames import frame_detail, frame_rates, frame_totals
from .groups import RESPONSE_BANDS


def process_all_keyboard_data(keyboard_data, test_info=None):
    index = build_trace_record_index(test_info)
    responses, animations, values = [], [], []
    for record in filter(None, keyboard_data):
        common = {
            "SN": record.get("serial") or record.get("sn") or "-",
            "Loop": record.get("round") or record.get("loop") or "-",
            "Case": record.get("case") or record.get("case_name") or "UNKNOWN",
            "Trace": record.get("trace_name", "-"),
            "Scene": lookup_trace_description(record, index),
            "Package": record.get("name") or record.get("new_package") or "UNKNOWN",
            "AnimatorType": record.get("animator_type", "-"),
        }
        response = record.get("response_time")
        if isinstance(response, (int, float)) and not isinstance(response, bool) and response >= 0:
            values.append(response)
        responses.append({**common, "ResponseTime": response if response is not None else "-"})

        frames = record.get("animation_frames")
        if frames:
            animations.append({**common, **frame_detail(frames)})

    return {
        "sheets_data": {"response": responses, "animation": animations},
        "summary_data": {
            "keyboard_popup_count": len(responses),
            "keyboard_response_values": values,
            "keyboard_frame_summary": {**frame_totals(animations), "Animations": len(animations)},
        },
    }


def keyboard_response_trace(summary_data):
    scene = "输入法弹出响应-Trace"
    count = summary_data.get("keyboard_popup_count") or 0
    values = summary_data.get("keyboard_response_values") or []
    mean, std = avg_and_std(values)
    rows = [
        summary_row(scene, "输入法唤起次数", count),
        summary_row(scene, "响应耗时平均值(ms)", mean),
        summary_row(scene, "响应耗时标准差", std),
    ]
    # 沿用全部唤起次数作为分母，未取得任何响应值时不报告比例。
    denominator = (count or len(values)) if values else 0
    for low, high, label, level, _ in RESPONSE_BANDS:
        rows.append(summary_row(
            scene, f"{level}响应延迟次数（{label}）/百次唤起",
            *range_percent(values, low, high, 100, denominator),
        ))
    return rows


def keyboard_animator_trace(total_time, summary_data):
    scene = "输入法弹出动效-Trace"
    count = summary_data.get("keyboard_popup_count")
    frames = summary_data.get("keyboard_frame_summary") or {}
    return [
        summary_row(scene, "输入法唤起次数", count if count is not None else "-"),
        *frame_rates(scene, total_time, frames, count, "唤起"),
    ]
