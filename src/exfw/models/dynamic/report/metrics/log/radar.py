from collections import defaultdict
from collections.abc import Iterable
from itertools import zip_longest

from ...bd_jank.selection import jank_count
from ..rows import summary_row
from ..statistics import rate


def normalize_activity_string(activity_name_raw: str) -> str:
    """只归一化汇总分组键，明细页保留原始名称。"""
    activity_name_raw = (activity_name_raw or "").partition("@")[0]
    if "/" not in activity_name_raw:
        return activity_name_raw

    if activity_name_raw.startswith("VRI-"):
        activity_name_raw = activity_name_raw[4:]

    parts = activity_name_raw.split("/", 1)
    package_name = parts[0]
    activity_class_part = parts[1]

    if activity_class_part.startswith("."):
        full_activity_class_name = package_name + activity_class_part
    elif activity_class_part.startswith(package_name):
        full_activity_class_name = activity_class_part
    else:
        full_activity_class_name = f"{package_name}.{activity_class_part}"

    return f"{package_name}/{full_activity_class_name}"


def parse_marks(marks: list) -> list:
    """生成分段名"""
    if not marks:
        return []
    result = [f"Number({start}~{end}ms)" for start, end in zip(marks, marks[1:])]
    result.append(f"Number>{marks[-1]}")
    return result


def process_segment_data(
    filtered_datas: list,
    marks_key="Marks",
    group_by_type: bool = False,
) -> tuple:
    """通用分段数据处理函数，统计每个 Activity 在各个分段的掉帧次数。"""
    if not filtered_datas:
        return [], []

    marks = []
    for d in filtered_datas:
        if d.get(marks_key):
            marks = d[marks_key]
            break

    segment_names = parse_marks(marks)

    def _init_segment():
        segment = {
            "Activity": "",
            "Numbers": 0,
            **{name: 0 for name in segment_names},
        }
        if group_by_type:
            segment["Type"] = ""
        return segment

    segment_dict = defaultdict(_init_segment)

    for data in filtered_datas:
        activity_name = normalize_activity_string(data.get("Name", ""))
        type_name = data.get("Type") or ""

        if group_by_type:
            group_key = (activity_name, type_name)
        else:
            group_key = (activity_name,)

        segment_dict[group_key]["Activity"] = activity_name
        if group_by_type:
            segment_dict[group_key]["Type"] = type_name
        segment_dict[group_key]["Numbers"] += 1

        counts = data.get("Counts") or []
        for idx, count in enumerate(counts):
            if idx < len(segment_names):
                segment_dict[group_key][segment_names[idx]] += count

    return list(segment_dict.values()), segment_names


def sum_counts(bucket_counts: Iterable[list[int]]) -> list[int]:
    """按档位累加 BD 次数。"""
    total = []
    for counts in bucket_counts:
        total = [left + right for left, right in zip_longest(total, counts, fillvalue=0)]
    return total


def process_all_radar_data(radar_log_list: list):
    """整理性能雷达数据，返回表格输入和第 0 页汇总数据。"""

    all_records, summary_data = radar_summary(radar_log_list)

    return {
        "sheets_data": {
            "all_records": all_records,
            "max_counts": summary_data.get("max_counts", 0),
            "fluency_result": summary_data.get("fluency_result", []),
            "fluency_marks": summary_data.get("fluency_marks", []),
            "animation_result": summary_data.get("animation_result", []),
            "animation_marks": summary_data.get("animation_marks", []),
        },
        "summary_data": {
            "bd_animation_time": summary_data.get("animation_time"),
            "bd_fluency_time": summary_data.get("fluency_time"),
            "bd_animation": summary_data.get("bd_animation", {}),
            "bd_fluency": {
                "duration_bucket_counts": summary_data.get("fluency_counts", []),
            },
        },
    }


def radar_summary(radar_log_list: list) -> tuple:
    """按指标汇总解析记录，单独构造 Excel 明细行。"""
    durations = defaultdict(int)
    max_counts = 0
    all_records = []

    if not radar_log_list:
        return [], {}

    fluency_datas = []
    animation_datas = []
    for item in radar_log_list:
        result_dict = item.get("result") or {}
        for metric_name, target_list in (
            ("parse_fluency_fling_jank", fluency_datas),
            ("parse_animation_jank", animation_datas),
        ):
            metric_data = result_dict.get(metric_name)
            if not isinstance(metric_data, dict) or metric_data.get("data") is None:
                continue

            # 空列表也有观测时长，缺失的指标不能借用另一项的时长。
            durations[metric_name] += metric_data.get("time") or 0
            for record in metric_data["data"]:
                target_list.append(record)
                counts = record.get("Counts") or []
                max_counts = max(max_counts, len(counts))
                all_records.append({
                    **record,
                    "sn": item.get("serial", ""),
                    "loop": item.get("round", ""),
                    "case": item.get("case") or item.get("case_name", ""),
                    **{f"Count {i}": count for i, count in enumerate(counts)},
                })

    # 按 BD 原始 Type 汇总，报告场景需要的合并留给第 0 页。
    counts_by_type = defaultdict(list)
    for record in animation_datas:
        if kind := record.get("Type"):
            counts_by_type[kind].append(record.get("Counts") or [])

    bd_animation = {}
    for kind, bucket_counts in counts_by_type.items():
        counts = sum_counts(bucket_counts)
        bd_animation[kind] = {
            "duration_bucket_counts": counts,
        }

    fluency_result, fluency_marks = process_segment_data(fluency_datas)
    fluency_counts = sum_counts(record.get("Counts") or [] for record in fluency_datas)

    animation_result, animation_marks = process_segment_data(
        animation_datas, group_by_type=True
    )

    summary_data = {
        "animation_time": durations.get("parse_animation_jank"),
        "fluency_time": durations.get("parse_fluency_fling_jank"),
        "max_counts": max_counts,
        "all_records": all_records,
        "fluency_result": fluency_result,
        "fluency_marks": fluency_marks,
        "fluency_counts": fluency_counts,
        "animation_result": animation_result,
        "animation_marks": animation_marks,
        "bd_animation": bd_animation,
    }

    return all_records, summary_data


def _radar_rates(scene, metrics, duration, total, action, has_counts):
    """千小时基于观测时长，百次基于动作次数。缺失观测时两者均不计算。"""
    hours = duration / 3600 if duration is not None else None
    rows = []
    for unit, denominator, multiplier in (("千小时", hours, 1000), (f"百次{action}", total, 100)):
        for name, count, standard in metrics:
            value = label = "-"
            if duration is not None and denominator > 0 and (total > 0 or has_counts):
                value, label = rate(count, denominator, multiplier)
            rows.append(summary_row(
                scene, f"{name}/{unit}", value, label, standard if unit == "千小时" else "-",
            ))
    return rows


def app_animator_log(summary_data, action_stats):
    """按场景合并动效分档。沿用启退口径，严重卡顿包含第 2 档及之后。"""
    scenes = (
        ("应用启动退出动效", ("HOME_TO_APP_ANIMATION", "APP_TO_HOME_ANIMATION"), "total_start_exit", "启退"),
        ("下拉通控动效", ("APP_CONTROL_CENTER_PANEL", "APP_NOTIFICATION_PANEL"), "total_panel_opens", "动效"),
        ("桌面滑动", ("LAUNCHER_SLIDE_ANIMATION",), "total_home_slides", "动效"),
        ("负一屏动效", ("HIBOARD_SLIDE_OUT", "HIBOARD_SLIDE_IN"), "total_hiboard_slides", "动效"),
        ("下拉搜索动效", ("PULL_TO_SEARCH_ANIMATION",), "total_home_search_slides", "动效"),
    )
    animation = summary_data.get("bd_animation") or {}
    duration = summary_data.get("bd_animation_time")
    rows = []
    for title, types, total_key, action in scenes:
        scene = f"{title}（性能雷达）"
        total = action_stats.get(total_key, 0)
        counts = sum_counts(animation[kind]["duration_bucket_counts"] for kind in types if kind in animation)
        metrics = (
            ("总卡顿次数（>50ms）", jank_count(counts), "250/500" if action == "启退" else "-"),
            ("轻微卡顿次数（50~84ms）", sum(counts[1:2]), "-"),
            ("明显卡顿次数（84~134ms）", sum(counts[2:3]), "-"),
            ("严重卡顿次数（>84ms）", sum(counts[2:]), "0/200" if action == "启退" else "-"),
        )
        rows.append(summary_row(scene, "总动效次数", total))
        rows.extend(_radar_rates(scene, metrics, duration, total, action, any(counts)))
    return rows


def app_swipe_log(summary_data, total_swipes):
    scene = "应用内滑动（性能雷达7.0）"
    counts = (summary_data.get("bd_fluency") or {}).get("duration_bucket_counts") or []
    duration = summary_data.get("bd_fluency_time")
    total = total_swipes if isinstance(total_swipes, (int, float)) else 0
    metrics = (
        ("轻微卡顿次数（25~58ms）", sum(counts[1:2]), "-"),
        ("明显卡顿次数（58~133ms）", sum(counts[2:4]), "-"),
        ("严重卡顿次数（>133ms）", sum(counts[4:]), "0/200"),
        ("明显+严重卡顿次数（>58ms）", sum(counts[2:]), "500/2000"),
    )
    return [
        summary_row(scene, "总次数", total),
        *_radar_rates(scene, metrics, duration, total, "滑动", bool(counts)),
    ]
