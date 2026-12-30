"""按设备和轮次选择报告范围，组装执行概况与解析明细。"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from ...result.parsed_store import PARSED_FILENAME
from ...result.reader import ResultSession, discover_sessions, normalize_serial_filter
from .execution import build_test_info
from .local import load_local_results
from .remote import ReportDataFetcher
from .transform import expand_artifact_results, route_log_data_by_metric, route_trace_data_by_metric


@dataclass(frozen=True)
class ReportDataset:
    """保留原始结果、执行上下文和按指标路由后的明细。"""

    case_results: list[dict[str, Any]]
    test_info: dict[str, Any]
    trace_data: dict[str, list[dict[str, Any]]]
    log_data: dict[str, list[dict[str, Any]]]
    report_tasks: list[ResultSession] = field(default_factory=list)
    selected_round: int | None = None


class NoReportData(ValueError):
    """当前筛选范围内没有可用于生成性能报告的数据。"""


def build_report_dataset(
    *,
    runner_output_dir: str,
    serial: str | list[str] | tuple[str, ...] | None = None,
    round: int | None = None,
    fetcher: ReportDataFetcher | None = None,
    source: str = "local",
    parsed_filename: str = PARSED_FILENAME,
) -> ReportDataset:
    """从设备会话父目录读取会话，构造本地或服务端报表数据集。"""

    if source not in ("server", "local"):
        raise ValueError(f"不支持的报告数据源：{source}")
    if source == "server" and parsed_filename != PARSED_FILENAME:
        raise ValueError("指定解析文件只适用于本地报告")
    data_fetcher = (fetcher or ReportDataFetcher()) if source == "server" else None
    serial_filter = normalize_serial_filter(serial)

    discovered = discover_sessions(
        runner_output_dir,
        require_task_id=source == "server",
    )
    tasks = [task for task in discovered if serial_filter is None or task.main_serial in serial_filter]

    if not tasks:
        raise NoReportData("结果父目录下没有符合条件的设备会话。")

    all_case_results: list[dict[str, Any]] = []
    log_rows = []

    def add_results(rows, session_key, default_serial=None):
        all_case_results.extend(rows)
        for log in expand_artifact_results(rows, "log_result"):
            log["session_key"] = session_key
            log["serial"] = log.get("serial") or default_serial
            log_rows.append(log)

    if data_fetcher is not None:
        # 新版 runner 多床共用一个批次 ID，按 ID 只拉取一次，在本地按设备筛选。
        # 旧服务端的 serial 过滤会漏数据。缺少序列号的旧记录仅适用于独立会话。
        session_counts = Counter(task.task_id for task in discovered)
        selected = defaultdict(set)
        for task in tasks:
            selected[task.task_id].add(task.main_serial)
        for task_id, serials in selected.items():
            rows = []
            for row in data_fetcher.fetch_case_results(task_id=task_id, round=round):
                sn = row.get("serial")
                if (sn and sn in serials) or (session_counts[task_id] == 1 and (not sn or None in serials)):
                    rows.append(row)
            add_results(rows, task_id, next(iter(serials)) if session_counts[task_id] == 1 else None)
    else:
        for task in tasks:
            add_results(load_local_results(task, round, parsed_filename), str(task.task_dir))

    if not all_case_results:
        raise NoReportData("没有可用于生成性能报告的解析数据。")

    trace_rows = expand_artifact_results(all_case_results, "trace_result")
    trace_data = route_trace_data_by_metric(trace_rows)
    log_data = route_log_data_by_metric(log_rows)
    test_info = build_test_info(tasks, all_case_results, round, source)

    return ReportDataset(
        case_results=all_case_results,
        test_info=test_info,
        trace_data=trace_data,
        log_data=log_data,
        report_tasks=tasks,
        selected_round=round,
    )
