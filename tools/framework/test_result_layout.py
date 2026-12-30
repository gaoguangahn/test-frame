"""Offline result storage checks using isolated local files, without devices."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from exfw.common.json_file import atomic_write_json
from exfw.pytest_framework.result.models import CaseResult
from exfw.pytest_framework.result.store import SessionResultStore


class ResultLayoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(__file__).parent / ("result-test-" + uuid.uuid4().hex)
        self.temp.mkdir()
        self.addCleanup(shutil.rmtree, self.temp)

    def store(self, layout=None):
        config = SimpleNamespace(output_dir=self.temp / "outputs", testbed_name="lab_a",
                                 config_path=self.temp / "project.yaml", device_specs=(),
                                 task_id="batch-123")
        if layout is not None:
            config.artifact_layout = layout
        return SessionResultStore(config)

    def read(self, store):
        return json.loads(store.path.read_text(encoding="utf-8"))

    def case(self, name="A", outcome="passed", **values):
        return CaseResult(case_id=name, nodeid=f"test.py::{name}", case_name=name,
                          outcome=outcome, **values)

    def test_legacy_mock_keeps_dynamic_schema_fields_and_merge_order(self):
        store = self.store()
        store.initialize()
        store.update_case_extension(2, "A", "test.py::A", "dynamic_model", {"capture": {"a": 1}})
        store.update_case_extension(2, "A", "test.py::A", "dynamic_model", {"capture": {"b": 2}})
        for number, outcome in ((2, "failed"), (1, "skipped"), (2, "passed")):
            store.set_case(number, CaseResult("A", "test.py::A", "A", outcome=outcome))
        store.update_round_extension(2, "dynamic_model", {"capture": "done"})
        store.finish(0)
        data = self.read(store)
        self.assertEqual(list(data), ["testbed", "config_path", "output_dir", "artifact_layout",
                                    "started_at", "devices", "stopped_at", "duration", "exitstatus",
                                    "schema_version", "summary", "rounds", "extensions"])
        self.assertEqual((2, "round"), (data["schema_version"], data["artifact_layout"]))
        self.assertEqual([2, 1], [item["round"] for item in data["rounds"]])
        case = data["rounds"][0]["cases"][0]
        self.assertEqual(list(case), ["case_id", "nodeid", "case_name", "outcome", "duration",
                                    "started_at", "stopped_at", "longrepr", "failure", "steps",
                                    "artifacts", "time_source", "time_context", "extensions"])
        self.assertEqual({"dynamic_model": {"capture": {"a": 1, "b": 2}}}, case["extensions"])
        self.assertEqual({"total": 2, "passed": 1, "failed": 0, "skipped": 1, "error": 0}, data["summary"])

    def test_plain_case_has_no_artificial_round_or_repeat(self):
        store = self.store("case")
        store.initialize()
        self.assertEqual([], self.read(store)["cases"])
        store.set_case(None, self.case())
        store.finish(0)
        data = self.read(store)
        self.assertEqual((3, "case", "batch-123"),
                         (data["schema_version"], data["artifact_layout"], data["task_id"]))
        self.assertEqual(list(data), ["testbed", "config_path", "output_dir", "artifact_layout",
                                     "started_at", "devices", "stopped_at", "duration", "exitstatus",
                                     "schema_version", "summary", "extensions", "cases", "task_id"])
        self.assertNotIn("rounds", data)
        self.assertNotIn("round", data["cases"][0])
        self.assertNotIn("repeat", data["cases"][0])
        self.assertEqual(1, data["summary"]["passed"])

    def test_repeats_preserve_failure_and_merge_only_matching_execution(self):
        store = self.store("case")
        store.update_case_extension(None, "A", "test.py::A", "sample", {"started": True}, repeat=1)
        store.set_case(None, self.case(outcome="failed", repeat=1, failure={"phase": "setup"}))
        store.set_case(None, self.case(repeat=2))
        store.set_case(None, self.case(outcome="failed", repeat=1,
                                       failure={"phase": "setup", "message": "original failure"}))
        data = self.read(store)
        self.assertEqual([1, 2], [item["repeat"] for item in data["cases"]])
        self.assertEqual(["failed", "passed"], [item["outcome"] for item in data["cases"]])
        self.assertEqual({"sample": {"started": True}}, data["cases"][0]["extensions"])
        self.assertEqual({}, data["cases"][1]["extensions"])
        self.assertEqual(2, data["summary"]["total"])
        self.assertEqual(1, data["summary"]["failed"])

    def test_two_rounds_with_three_repeats_have_ten_records(self):
        store = self.store("case")
        expected = []
        for number in (1, 2):
            for name, repeat in (("A", None), ("B", 1), ("B", 2), ("B", 3), ("C", None)):
                store.set_case(number, self.case(name, round=number, repeat=repeat))
                expected.append((name, number, repeat))
        data = self.read(store)
        self.assertEqual(expected, [(case["case_id"], case["round"], case.get("repeat"))
                                    for case in data["cases"]])
        self.assertEqual(10, data["summary"]["total"])
        self.assertNotIn("rounds", data)

    def test_business_parameters_and_unfinished_extension_are_counted_separately(self):
        store = self.store("case")
        store.set_case(None, self.case("A[red]"))
        store.set_case(None, self.case("A[blue]", outcome="unknown"))
        store.update_case_extension(None, "pending", "test.py::pending", "sample", {"value": 1})
        store.finish(1)
        data = self.read(store)
        self.assertEqual(3, len(data["cases"]))
        self.assertEqual({"total": 2, "passed": 1, "failed": 0, "skipped": 0, "error": 1}, data["summary"])

    def test_failed_commit_restores_file_and_memory(self):
        for layout in ("round", "case"):
            with self.subTest(layout=layout):
                store = self.store(layout)
                number = 1 if layout == "round" else None
                store.set_case(number, CaseResult("A", "test.py::A", "A", outcome="failed"))
                previous = self.read(store)
                with patch("exfw.pytest_framework.result.store.atomic_write_json", side_effect=OSError("disk")):
                    with self.assertRaises(OSError):
                        store.set_case(number, CaseResult("B", "test.py::B", "B", outcome="passed"))
                self.assertEqual(previous, self.read(store))
                self.assertEqual(previous, store._serialized())

    def test_conflicting_execution_rolls_back_and_generic_round_extension_is_rejected(self):
        store = self.store("case")
        store.set_case(None, self.case())
        previous = self.read(store)
        with self.assertRaises(ValueError):
            store.set_case(None, CaseResult("A", "other.py::A", "A"))
        with self.assertRaises(ValueError):
            store.update_round_extension(1, "sample", {"value": 1})
        self.assertEqual(previous, self.read(store))

    def test_failed_rewrite_preserves_nested_extensions_counts_and_next_position(self):
        store = self.store("round")
        store.set_case(1, CaseResult("A", "test.py::A", "A", outcome="passed"))
        store.update_case_extension(1, "A", "test.py::A", "sample", {"capture": {"status": "ok"}}, flush=True)
        previous = self.read(store)
        with patch("exfw.pytest_framework.result.store.atomic_write_json", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                store.update_case_extension(1, "A", "test.py::A", "sample", {"capture": {"status": "bad"}},
                                            flush=True)
            with self.assertRaises(OSError):
                store.set_case(1, CaseResult("A", "test.py::A", "A", outcome="failed"))
            with self.assertRaises(OSError):
                store.update_round_extension(2, "sample", {"partial": True}, flush=True)
        self.assertEqual(previous, store._serialized())
        store.set_case(1, CaseResult("B", "test.py::B", "B", outcome="skipped"))
        store.set_case(1, CaseResult("A", "test.py::A", "A", outcome="failed"))
        saved = self.read(store)
        self.assertEqual([c["case_id"] for c in saved["rounds"][0]["cases"]], ["A", "B"])
        self.assertEqual(saved["summary"], dict(total=2, passed=0, skipped=1, failed=1, error=0))

    def test_round_view_groups_flat_executions_and_keeps_empty_rounds(self):
        store = self.store("round")
        store.update_round_extension(3, "sample", {"started": True})
        store.set_case(2, self.case(repeat=1))
        store.set_case(1, self.case(repeat=1))
        store.set_case(2, self.case(repeat=2))
        store.set_case(2, self.case(repeat=1, outcome="failed"))
        self.assertEqual([(2, 1), (1, 1), (2, 2)], [(c.round, c.repeat) for c in store.data.cases])
        self.assertIsNone(store.get_case(2, "A"))
        self.assertIs(store.data.cases[2], store.get_case(2, "A", repeat=2))
        self.assertIs(store.data.cases[2], store.data.rounds[1].cases[1])
        rounds = self.read(store)["rounds"]
        self.assertEqual([3, 2, 1], [r["round"] for r in rounds])
        self.assertEqual({"round": 3, "cases": [], "extensions": {"sample": {"started": True}}}, rounds[0])
        self.assertEqual(["failed", "passed"], [c["outcome"] for c in rounds[1]["cases"]])
        self.assertNotIn("repeat", rounds[1]["cases"][1])
        self.assertNotIn("round", rounds[1]["cases"][1])

    def test_extensions_share_one_case_commit_and_snapshots_are_stable(self):
        store = self.store("round")
        store.initialize()
        with patch("exfw.pytest_framework.result.store.atomic_write_json", wraps=atomic_write_json) as write:
            store.update_extension("sample", {"session": 1})
            store.update_round_extension(1, "sample", {"round": 1})
            store.update_case_extension(1, "A", "test.py::A", "sample", {"capture": {"status": "ok"}})
            snapshot = store.data
            self.assertEqual([], self.read(store)["rounds"])
            write.assert_not_called()
            report = self.case(steps=[{"id": 1}], extensions={"sample": {"capture": {"status": "old", "id": 2}}})
            store.set_case(1, report)
            report.steps[0]["id"] = 3
            self.assertEqual(1, write.call_count)
            self.assertEqual("pending", snapshot.cases[0].outcome)
            self.assertEqual(0, snapshot.summary["total"])
            self.assertEqual({"status": "ok"}, snapshot.cases[0].extensions["sample"]["capture"])
            saved = self.read(store)
            self.assertEqual(store._serialized(), saved)
            self.assertEqual({"sample": {"session": 1}}, saved["extensions"])
            self.assertEqual({"sample": {"round": 1}}, saved["rounds"][0]["extensions"])
            case = saved["rounds"][0]["cases"][0]
            self.assertEqual({"status": "ok", "id": 2}, case["extensions"]["sample"]["capture"])
            store.update_extension("sample", {"session": 2})
            store.update_round_extension(1, "sample", {"round": 2}, flush=True)
            self.assertEqual(2, write.call_count)
            saved = self.read(store)
            self.assertEqual(2, saved["extensions"]["sample"]["session"])
            self.assertEqual(2, saved["rounds"][0]["extensions"]["sample"]["round"])
            self.assertEqual(1, snapshot.extensions["sample"]["session"])
            self.assertEqual(1, snapshot.rounds[0].extensions["sample"]["round"])

    def test_failed_immediate_writes_preserve_prior_pending_updates_for_finish_retry(self):
        store = self.store("round")
        store.initialize()
        previous = self.read(store)
        store.update_case_extension(1, "A", "test.py::A", "sample", {"capture": {"status": "ok"}})
        pending = store.data
        expected = deepcopy(store._serialized())
        with patch("exfw.pytest_framework.result.store.atomic_write_json", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                store.set_case(1, self.case())
            with self.assertRaises(OSError):
                store.update_case_extension(1, "B", "test.py::B", "sample", {"bad": True}, flush=True)
            with self.assertRaises(OSError):
                store.update_round_extension(2, "sample", {"bad": True}, flush=True)
            with self.assertRaises(OSError):
                store.update_extension("sample", {"bad": True}, flush=True)
            with self.assertRaises(OSError):
                store.finish(1)
        self.assertIs(store.data, pending)
        self.assertEqual(expected, store._serialized())
        self.assertIsNone(store.get_case(1, "B"))
        self.assertEqual(previous, self.read(store))
        store.finish(1)
        saved = self.read(store)
        self.assertEqual(1, saved["exitstatus"])
        self.assertEqual(expected["rounds"], saved["rounds"])
        self.assertEqual(expected["extensions"], saved["extensions"])
        self.assertEqual(expected["summary"], saved["summary"])
        self.assertEqual(expected, store._serialized(pending))

    def test_concurrent_updates_retain_all_fields_when_report_arrives(self):
        store = self.store("case")

        def update(index):
            if index == 5:
                store.set_case(None, self.case())
            else:
                store.update_case_extension(None, "A", "test.py::A", "sample", {"data": {str(index): index}})

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(update, range(20)))
        store.finish(0)
        [case] = self.read(store)["cases"]
        self.assertEqual("passed", case["outcome"])
        self.assertEqual({str(i): i for i in range(20) if i != 5}, case["extensions"]["sample"]["data"])

    def test_skill_readers_keep_v2_and_select_generic_repeat_nodeids(self):
        root = Path(__file__).resolve().parents[2]
        scripts = [root / directory / "skills/generate-case/scripts/case_result.py"
                   for directory in (".agents", ".claude")]
        self.assertEqual(scripts[0].read_bytes(), scripts[1].read_bytes())
        for script in scripts:
            with self.subTest(script=script):
                reader = runpy.run_path(str(script))
                case = {"nodeid": "test.py::A", "case_id": "A", "outcome": "failed",
                        "failure": {"phase": "call", "type": "AssertionError", "message": "failed"},
                        "longrepr": "[call]\nfailed\n[teardown]\ncleanup failed",
                        "extensions": {"dynamic_model": {"action_stats": {"click": 2}}}}
                legacy = {"schema_version": 2, "rounds": [{"round": 1, "cases": [case]}]}
                [(number, selected)] = reader["select"](legacy, case["nodeid"], None)
                value = reader["summarize"](legacy, number, selected, self.temp / "session_result.json")
                self.assertEqual((2, 1, {"click": 2}),
                                 (value["schema_version"], value["round"], value["action_stats"]))
                self.assertEqual(["call", "teardown"], value["recorded_failure_phases"])
                self.assertNotIn("repeat", value)
                self.assertEqual(1, len(value["cleanup_errors"]))
                self.assertIsNone(value["capture_enabled"])
                self.assertIsNone(value["capture_errors"])

                issue = {"name": "radar", "stage": "end", "error": "export failed"}
                case["extensions"]["dynamic_model"]["capture"] = {"logs": [], "traces": [], "errors": [issue]}
                legacy["extensions"] = {"dynamic_model": {"capture_enabled": True}}
                value = reader["summarize"](legacy, number, selected, self.temp / "session_result.json")
                self.assertIs(value["capture_enabled"], True)
                self.assertEqual([issue], value["capture_errors"])

                store = self.store("case")
                for repeat, outcome in ((1, "failed"), (2, "passed")):
                    result = self.case(outcome=outcome, repeat=repeat)
                    result.nodeid = f"test.py::A[repeat_{repeat:03d}]"
                    store.set_case(None, result)
                command = [sys.executable, str(script), str(store.path), "--nodeid",
                           "test.py::A[repeat_001]"]
                completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(0, completed.returncode, completed.stderr)
                value = json.loads(completed.stdout)
                self.assertEqual((3, 1, "failed"),
                                 (value["schema_version"], value["repeat"], value["outcome"]))
                self.assertNotIn("round", value)

    def test_skill_reader_generic_round_selection_and_invalid_numbers(self):
        script = Path(__file__).resolve().parents[2] / ".agents/skills/generate-case/scripts/case_result.py"
        reader = runpy.run_path(str(script))
        case = {"nodeid": "test.py::A", "outcome": "passed"}
        data = {"schema_version": 3, "artifact_layout": "case",
                "cases": [{**case, "round": 1}, {**case, "round": 2}]}
        self.assertEqual(2, len(reader["select"](data, case["nodeid"], None)))
        [(number, selected)] = reader["select"](data, case["nodeid"], 2)
        self.assertEqual(2, reader["summarize"](data, number, selected, "result.json")["round"])
        self.assertEqual([], reader["select"](data, case["nodeid"], 3))
        for key in ("round", "repeat"):
            for invalid in (None, True, 0, -1, "1"):
                with self.subTest(key=key, invalid=invalid), self.assertRaises(ValueError):
                    reader["select"]({"schema_version": 3, "artifact_layout": "case",
                                      "cases": [{**case, key: invalid}]}, case["nodeid"], None)


if __name__ == "__main__":
    unittest.main()
