"""将设备级本地解析数据转换为报告内部的数据格式。"""
from ...result.reader import ResultSession, iter_session_cases, load_parsed_rounds


def load_local_results(task: ResultSession, selected_round: int | None, parsed_filename: str) -> list[dict]:
    dynamic_run = (task.session_data.get("extensions") or {}).get("dynamic_model") or {}
    run_id = dynamic_run.get("local_run_id")
    cases = {(case.get("round"), case.get("case_id")): case for case in iter_session_cases(task.session_data)}
    results = []
    for round_data in load_parsed_rounds(task.task_dir, run_id, parsed_filename):
        number = round_data.get("round")
        if selected_round is not None and number != selected_round:
            continue
        context = {"task_id": task.task_id, "serial": task.main_serial, "round": number}
        if round_data.get("round_logs"):
            results.append({**context, "case": "__round_logs__", "step": "__round__", "log_result": round_data["round_logs"], "trace_result": []})
        parsed_cases = round_data.get("cases")
        for parsed in parsed_cases if isinstance(parsed_cases, list) else []:
            if not isinstance(parsed, dict):
                continue
            case = cases.get((number, parsed.get("case_id")))
            if case is None or case.get("nodeid") != parsed.get("nodeid"):
                continue
            dynamic = (case.get("extensions") or {}).get("dynamic_model") or {}
            results.append({**context, "case": parsed.get("case_name"), "case_id": parsed.get("case_id"), "nodeid": parsed.get("nodeid"), "step": "__case__", "action_stats": dynamic.get("action_stats") or {}, "log_result": parsed.get("log_results") or [], "trace_result": parsed.get("trace_results") or []})
    return results
