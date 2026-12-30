"""启退动效的 Launcher 和 Motion 帧统计。"""
from collections import defaultdict

from ..rows import summary_row
from .context import build_trace_record_index, lookup_trace_description
from .frames import frame_detail, frame_rates, frame_totals


def process_all_animator_data(startup_transition, exit_animation, test_info=None):
    index = build_trace_record_index(test_info)
    sheets = {}
    summary = {}
    for kind, key in (("launcher", "animation_frames"), ("engine", "transaction_frames")):
        rows = []
        for action, records in (("Startup", startup_transition), ("Exit", exit_animation)):
            for record in filter(None, records or []):
                frames = record.get(key)
                if not frames:
                    continue
                rows.append({
                    "SN": record.get("serial") or record.get("sn") or "-",
                    "Loop": record.get("round") or record.get("loop") or "-",
                    "Case": record.get("case") or record.get("case_name") or "-",
                    "Trace": record.get("trace_name") or "-",
                    "Package": record.get("name") or record.get("new_package") or "-",
                    "Animation": action,
                    "Scene": lookup_trace_description(record, index),
                    **frame_detail(frames),
                })
        sheets[f"{kind}_detail"] = rows
        sheets[f"{kind}_summary"] = _group_frames(rows)
        summary[f"startexit_{kind}_frame_summary"] = {**frame_totals(rows), "AnimatorCounts": len(rows)}
    return {"sheets_data": sheets, "summary_data": summary}


def _group_frames(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["Package"], row["Animation"], row["Scene"]].append(row)
    return [
        {"Package": package, "Animation": action, "Scene": scene, **frame_totals(group)}
        for (package, action, scene), group in groups.items()
    ]


def launch_animator_trace(total_time, summary_data):
    return _animator_rows(
        "应用启动退出动效-Trace（launcher）", total_time, summary_data.get("startexit_launcher_frame_summary")
    )


def motion_animator_trace(total_time, summary_data):
    return _animator_rows(
        "应用启动退出动效-Trace（motion）", total_time, summary_data.get("startexit_engine_frame_summary")
    )


def _animator_rows(scene, total_time, summary):
    count = summary.get("AnimatorCounts", 0) if summary else None
    return [
        summary_row(scene, "总动效次数", count if count is not None else "-"),
        *frame_rates(scene, total_time, summary or {}, count, "启退"),
    ]
