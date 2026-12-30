from .log.events_log import click_transition_log, startup_spend_log
from .log.io_measure import io_measure_log
from .log.io_stat import io_stat_log
from .log.memory import memory_misc_log
from .log.radar import app_animator_log, app_swipe_log
from .trace.click import click_transition_trace
from .trace.startup import startup_response_trace, startup_spend_trace
from .trace.thread_states import click_misc_trace, startup_misc_trace


def build_summary(summary_data, test_info):
    """按报告中的既定顺序组织汇总指标和页首信息。"""
    actions = test_info.get("action_stats") or {}
    rows = [
        *startup_response_trace(summary_data),
        *startup_spend_trace(summary_data),
        *click_transition_trace(summary_data),
        *app_animator_log(summary_data, actions),
        *app_swipe_log(summary_data, actions.get("total_swipes", 0)),
        *startup_misc_trace(summary_data),
        *click_misc_trace(summary_data),
        *io_measure_log(summary_data),
        *io_stat_log(summary_data),
        *memory_misc_log(summary_data),
    ]
    if "event_startup_values" in summary_data:
        rows.extend(startup_spend_log(summary_data))
        rows.extend(click_transition_log(summary_data))
    return rows, _build_header_info(test_info)


def _build_header_info(test_info):
    """从 test_info 构造 summary 顶部展示信息。"""

    devices = test_info.get("devices") or {}
    case_summary = test_info.get("case_summary") or {}
    duration_seconds = test_info.get("duration_seconds")

    return {
        "设备数": len(devices),
        "总测试时间": _format_duration(duration_seconds),
        "用例总数": case_summary.get("total", 0),
        "通过率": _format_pass_rate(case_summary.get("pass_rate", 0)),
        "devices": devices,
    }


def _format_duration(seconds):
    if seconds is None:
        return "-"
    hours, rest = divmod(int(seconds), 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}小时{minutes}分钟{seconds}秒"


def _format_pass_rate(pass_rate):
    if isinstance(pass_rate, bool):
        return "0%"

    if not isinstance(pass_rate, (int, float)):
        return "0%"

    return f"{round(pass_rate * 100, 2)}%"
