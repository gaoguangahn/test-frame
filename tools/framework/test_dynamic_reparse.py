"""重算任务后，用指定解析文件独立生成 Excel。"""
import json

import pytest
from openpyxl import load_workbook

from exfw.models.dynamic.analyse.profile import AnalysisProfile
from exfw.models.dynamic.report import __main__ as report_cli
from exfw.models.dynamic.report.data.dataset import build_report_dataset
from exfw.models.dynamic.tools import reparse_case_results as reparse


def _capture(name, path, stage):
    log = {"name": name, "path": path, "stage": stage}
    return {"dynamic_model": {"capture": {"logs": [log], "traces": [], "errors": []}}}


def _bed(root, serial):
    bed = root / serial
    bed.mkdir()
    groups = []
    for number in (1, 2):
        events = f"EventsLog{number}.log"
        (bed / events).write_text(
            f"12-21 15:00:01.000  1  2 I wm_activity_launch_time: [0,9,app/.Main,{number}]\n",
            encoding="utf-8",
        )
        snapshot = f"memory{number}.txt"
        (bed / snapshot).write_text(f"MemFree: {number} kB\n", encoding="utf-8")
        case = {"case_id": "a", "nodeid": "suite::test_a", "case_name": "test_a", "outcome": "failed",
                "extensions": _capture("proc_memory", snapshot, "end")}
        groups.append({"round": number, "cases": [case], "extensions": _capture("events_log", events, "stop")})
    session = {"devices": [{"name": "main", "serial": serial}], "rounds": groups,
               "extensions": {"dynamic_model": {"local_run_id": serial}}}
    (bed / "session_result.json").write_text(json.dumps(session), encoding="utf-8")
    (bed / "parsed_results.json").write_text("{}", encoding="utf-8")
    return bed


def test_reparse_whole_batch_and_generate_separate_workbook(tmp_path, monkeypatch):
    profile = AnalysisProfile(trace={}, log={"events_log": ["parse_events_log"], "proc_memory": ["parse_proc_memory"]})
    monkeypatch.setattr(reparse, "load_analysis_profile", lambda: profile)
    beds = [_bed(tmp_path, serial) for serial in ("A", "B")]
    manifest = {"tasks": [{"output_dir": bed.name, "main_serial": bed.name} for bed in beds]}
    (tmp_path / "task_result.json").write_text(json.dumps(manifest), encoding="utf-8")
    original = {path: path.read_bytes() for path in tmp_path.rglob("*.json")}
    assert reparse.main(["--task-dir", str(tmp_path), "--output-name", "v2.json"]) == 0
    for bed in beds:
        parsed = json.loads((bed / "v2.json").read_bytes())
        assert parsed["local_run_id"] == bed.name
        assert [r["round"] for r in parsed["rounds"]] == [1, 2]
        for group in parsed["rounds"]:
            log, = group["round_logs"]
            case, = group["cases"]
            assert log["stage"] == "stop" and case["log_results"][0]["stage"] == "end"
            assert case["case_id"] == "a" and case["nodeid"] == "suite::test_a"

    output = tmp_path / "v2.xlsx"
    assert report_cli.main(["--task-dir", str(tmp_path), "--parsed-filename", "v2.json",
                            "--output", str(output)]) == 0
    book = load_workbook(output)
    assert [(row[0], row[1], row[9]) for row in list(book["16.EventsLog明细"].values)[1:]] == [
        ("A", 1, 1), ("A", 2, 2), ("B", 1, 1), ("B", 2, 2),
    ]
    assert book["10.内存数据"].max_row == 6
    book.close()
    assert all(path.read_bytes() == data for path, data in original.items())
    assert all(not (bed / "bd_jank").exists() for bed in beds)


def test_missing_or_mismatched_alternate_file_does_not_fall_back(tmp_path):
    a, b = (_bed(tmp_path, name) for name in ("A", "B"))
    (a / "v2.json").write_text('{"local_run_id":"A","rounds":[]}', encoding="utf-8")
    for wrong_file in (False, True):
        if wrong_file:
            (b / "v2.json").write_bytes((a / "v2.json").read_bytes())
        with pytest.raises(ValueError, match=r"B.*v2.json"):
            build_report_dataset(runner_output_dir=str(tmp_path), parsed_filename="v2.json")


def test_reparse_reports_actual_errors_and_preserves_existing_files(tmp_path):
    bed = _bed(tmp_path, "A")
    (bed / "memory2.txt").unlink()
    assert reparse.main(["--task-dir", str(tmp_path), "--output-name", "v2.json"]) == 1
    parsed = json.loads((bed / "v2.json").read_bytes())
    assert [r["cases"][0]["log_results"][0]["success"] for r in parsed["rounds"]] == [True, False]
    for name in ("v2.json", "parsed_results.json", "../outside.json"):
        with pytest.raises(ValueError):
            reparse.reparse_task(tmp_path, name)
