"""性能报告按轮选取执行结果，时间线与解析结果各自保留原有范围。"""
import json

from exfw.models.dynamic.report.data.dataset import build_report_dataset


def test_round_header_counts_finished_cases_even_without_timestamps_or_parsed_rows(tmp_path):
    bed = tmp_path / "main"
    bed.mkdir()
    case = {"case_id": "a", "case_name": "test_a", "nodeid": "test_a"}
    first = {**case, "outcome": "passed", "started_at": 10, "stopped_at": 12}
    second = {
        **case, "outcome": "failed", "started_at": 20, "stopped_at": 22,
        "extensions": {"dynamic_model": {"action_stats": {"swipe": 3}}},
    }
    session = {
        "duration": 60, "summary": {"total": 4, "passed": 2},
        "rounds": [
            {"round": 1, "cases": [first]},
            {"round": 2, "cases": [
                second,
                {"case_id": "b", "outcome": "passed"},
                {"case_id": "c", "outcome": "skipped"},
                {"case_id": "d", "outcome": "pending"},
            ]},
        ],
    }
    parsed = {"rounds": [{"round": n, "cases": [case]} for n in (1, 2)]}
    (bed / "session_result.json").write_text(json.dumps(session), encoding="utf-8")
    (bed / "parsed_results.json").write_text(json.dumps(parsed), encoding="utf-8")

    info = build_report_dataset(runner_output_dir=str(tmp_path), round=2).test_info
    assert info["case_summary"] == {"total": 3, "passed": 1, "pass_rate": 0.3333}
    assert info["duration_seconds"] == 60
    assert [r["started_at"] for r in info["case_records"]] == [20]
    assert info["action_stats"]["total_swipes"] == 3

    all_rounds = build_report_dataset(runner_output_dir=str(tmp_path)).test_info
    assert all_rounds["case_summary"] == {"total": 4, "passed": 2, "pass_rate": 0.5}
