"""整批重解析设备上的历史产物，保留原始会话、解析文件和报告。"""
from __future__ import annotations

import argparse
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from exfw.pytest_framework.core.artifacts import build_run_artifact_dir
from ..analyse.profile import load_analysis_profile
from ..analyse.service import AnalysisService
from ..result.models import ParsedCase, ParsedResults, ParsedRound, analysis_status, capture_files, capture_manifest
from ..result.parsed_store import PARSED_FILENAME, ParsedResultStore, parsed_result_path
from ..result.reader import ResultSession, discover_sessions


def _parse(service: AnalysisService, root: Path, record: dict, directory: Path | None, *, round_logs=False):
    dynamic = record.get("extensions", {}).get("dynamic_model", {})
    capture = capture_manifest(dynamic)
    logs, traces, scenes = capture_files(root, capture)
    # 仅旧会话可能没有清单。显式空清单不扫描目录，避免读入未交付的文件。
    if directory is not None:
        if "logs" not in capture and (directory / "logs").is_dir():
            logs = directory / "logs"
        if not round_logs and "traces" not in capture and (directory / "traces").is_dir():
            traces = directory / "traces"
    return service.parse(logs, None if round_logs else traces, "Honor", trace_scenes=scenes)


def _reparse_session(service: AnalysisService, task: ResultSession, output: Path) -> int:
    """按原来的轮次和用例身份组装明细，每床完成后一次写入。"""
    root = task.task_dir
    dynamic = task.session_data.get("extensions", {}).get("dynamic_model", {})
    result = ParsedResults(local_run_id=dynamic.get("local_run_id", ""))
    failed = 0
    for group in task.session_data.get("rounds", []):
        number = group["round"]
        directory = build_run_artifact_dir(output_dir=root, round_no=number)
        logs, _ = _parse(service, root, group, directory, round_logs=True)
        failed += analysis_status(logs, [])["failed"]
        parsed = ParsedRound(round=number, round_logs=logs)
        result.rounds.append(parsed)

        for case in group.get("cases", []):
            relative = (case.get("artifacts") or {}).get("case_dir")
            case_dir = (root / relative.replace("\\", "/")).resolve() if relative else None
            if case_dir is not None and not case_dir.is_relative_to(root):
                raise ValueError(f"用例产物目录超出会话范围：{case_dir}")
            logs, traces = _parse(service, root, case, case_dir)
            failed += analysis_status(logs, traces)["failed"]
            parsed.cases.append(ParsedCase(
                case_id=case["case_id"], nodeid=case["nodeid"], case_name=case["case_name"],
                log_results=logs, trace_results=traces,
            ))

    ParsedResultStore.write(output, result)
    print(f"{output}（{len(result.rounds)} 轮，解析异常 {failed} 项）")
    return failed


def reparse_task(task_dir: str | Path, output_name: str) -> int:
    """对整个任务按当前解析配置重算，返回包含解析错误的结果项数。"""
    sessions = discover_sessions(task_dir)
    if not sessions:
        raise ValueError(f"没有找到可重解析的测试床会话：{task_dir}")
    outputs = [parsed_result_path(task.task_dir, output_name) for task in sessions]
    for path in outputs:
        if path.name.casefold() == PARSED_FILENAME or path.exists():
            raise ValueError(f"请使用新的解析文件名，不能覆盖原有结果：{path}")

    profile = load_analysis_profile()
    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="historical-reparse") as pool:
        service = AnalysisService(pool, profile=profile)
        return sum(_reparse_session(service, task, path) for task, path in zip(sessions, outputs))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按当前配置重新解析整批日志和 Trace，每床生成一份新的 JSON。")
    parser.add_argument("--task-dir", required=True, type=Path, help="包含各测试床目录的任务目录")
    parser.add_argument("--output-name", required=True, help="新的解析文件名，例如 parsed_results_v2.json")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    try:
        failed = reparse_task(args.task_dir, args.output_name)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
