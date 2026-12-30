"""动态性能报告的批次范围、历史路径及服务端按床筛选。"""
import json
from unittest.mock import Mock

import pytest

from exfw.models.dynamic.report.data.dataset import NoReportData, build_report_dataset


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _bed(root, name, batch: str | None = "run"):
    case = {"nodeid": "test_demo.py::test_a", "case_id": "a", "case_name": "test_a"}
    rounds = [{"round": 1, "cases": [case]}]
    _write(root / name / "session_result.json", {
        "devices": [{"name": "main", "serial": name}],
        "extensions": {"dynamic_model": {"task_id": batch}},
        "rounds": rounds, "summary": {"total": 1, "passed": 1},
    })
    _write(root / name / "parsed_results.json", {"rounds": rounds})
    return {"output_dir": name, "main_serial": name}


def test_manifest_excludes_other_sessions_and_never_falls_back(tmp_path):
    a = _bed(tmp_path, "a")
    _bed(tmp_path, "unlisted")
    old = _bed(tmp_path, "old", batch="previous")
    manifest = tmp_path / "task_result.json"
    _write(manifest, {"task_id": "run", "tasks": [a, a, old, {"output_dir": "missing"}]})
    data = build_report_dataset(runner_output_dir=str(tmp_path))
    assert [row["serial"] for row in data.case_results] == ["a"]
    assert data.test_info["case_summary"]["total"] == 1
    _write(manifest, {"tasks": []})
    with pytest.raises(NoReportData):
        build_report_dataset(runner_output_dir=str(tmp_path))


def test_local_report_only_uses_details_from_current_run(tmp_path):
    case = {"case_id": "a", "nodeid": "test_a", "case_name": "test_a"}
    rounds = [{"round": 1, "cases": [case]}]
    _write(tmp_path / "main/session_result.json", {
        "extensions": {"dynamic_model": {"local_run_id": "current"}}, "rounds": rounds,
    })
    details = tmp_path / "main/parsed_results.json"
    _write(details, {"local_run_id": "old", "rounds": rounds})
    with pytest.raises(NoReportData):
        build_report_dataset(runner_output_dir=str(tmp_path))
    _write(details, {"local_run_id": "current", "rounds": rounds})
    assert build_report_dataset(runner_output_dir=str(tmp_path)).case_results[0]["case"] == "test_a"


def test_copied_legacy_manifest_and_manual_merge(tmp_path):
    original, copy = tmp_path / "original", tmp_path / "copy"
    _bed(original, "a")
    _bed(copy, "a", batch=None)
    _bed(copy, "b", batch=None)
    manual = build_report_dataset(runner_output_dir=str(copy))
    assert [row["serial"] for row in manual.case_results] == ["a", "b"]
    _write(copy / "task_result.json", {
        "output_dir": str(original), "tasks": [{"output_dir": str(original / "a")}],
    })
    data = build_report_dataset(runner_output_dir=str(copy))
    assert [task.task_dir for task in data.report_tasks] == [copy / "a"]


@pytest.mark.parametrize("serial, expected", [(None, ["a", "b"]), ("b", ["b"])])
def test_server_fetches_shared_batch_once_and_filters_locally(tmp_path, serial, expected):
    tasks = [_bed(tmp_path, "a"), _bed(tmp_path, "b")]
    _write(tmp_path / "task_result.json", {"task_id": "run", "tasks": tasks})
    fetcher = Mock()
    fetcher.fetch_case_results.return_value = [
        {"serial": sn, "action_stats": {"click": 1}} for sn in ("a", "b", "other", None)
    ]
    data = build_report_dataset(runner_output_dir=str(tmp_path), source="server",
                                fetcher=fetcher, serial=serial, round=1)
    fetcher.fetch_case_results.assert_called_once_with(task_id="run", round=1)
    assert [row["serial"] for row in data.case_results] == expected
    assert data.test_info["action_stats"]["total_clicks"] == len(expected)


def test_legacy_server_session_without_row_serial(tmp_path):
    _bed(tmp_path, "a", batch="first")
    _bed(tmp_path, "b", batch="second")
    fetcher = Mock()
    fetcher.fetch_case_results.return_value = [{"case": "test_a"}]
    data = build_report_dataset(runner_output_dir=str(tmp_path), source="server",
                                fetcher=fetcher, serial="b")
    fetcher.fetch_case_results.assert_called_once_with(task_id="second", round=None)
    assert data.case_results == [{"case": "test_a"}]
