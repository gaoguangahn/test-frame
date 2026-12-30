"""Offline checks: temporary EXFW fixtures only, no devices or network."""
import copy
import json
import os
from pathlib import Path
import shutil
import time
import unittest
from unittest.mock import patch
import uuid

import evidence


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        # Windows restricted tokens cannot reuse tempfile's mode=0o700 ACL.
        self.temp = Path(__file__).parent / ("evidence-test-" + uuid.uuid4().hex)
        self.temp.mkdir()
        self.addCleanup(shutil.rmtree, self.temp)
        self.root = self.temp.resolve() / "project"
        self.root.mkdir()
        self.since = time.time() - 10
        self.path = self.root / "outputs" / "private device" / "session_result.json"
        self.data = {
            "schema_version": 2, "artifact_layout": "round", "config_path": "secret.yaml",
            "output_dir": str(self.path.parent), "started_at": self.since + 1,
            "stopped_at": self.since + 2, "exitstatus": 1,
            "summary": {"total": 1, "failed": 1},
            "rounds": [{"round": 1, "cases": [{
                "case_id": "private_business", "nodeid": "private_source.py::secret",
                "case_name": "private_business", "outcome": "failed",
                "failure": {"phase": "call", "type": "AssertionError",
                            "message": "SECRET_LOG", "code": "SECRET_CODE", "file": "SECRET_PATH"},
            }]}], "devices": [{"serial": "SECRET_DEVICE"}],
        }
        self.write()

    def write(self, data=None, path=None):
        path = path or self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.data if data is None else data), encoding="utf-8")
        return path

    def result(self, text=None):
        return evidence.summary(text or str(self.path), self.root, self.since)

    def test_formats_and_redaction(self):
        formats = [str(self.path), f"调试输出目录 {self.path.parent}",
                   f"调试输出目录 `{self.path.parent}`", f"[结果](<{self.path}>)",
                   f"[结果]({self.path})", f"`{self.path}`", str(self.path).replace("/", "\\")]
        for text in formats:
            with self.subTest(text=text):
                value = self.result(text)
                self.assertIn("轮次1", value)
                self.assertIn("失败1", value)
                self.assertIn("会话已结束", value)
                self.assertIn("执行", value)
                self.assertIn("AssertionError", value)
                for secret in ("secret", "private", "SECRET", str(self.root), "修复成功"):
                    self.assertNotIn(secret, value)

    def test_relative_backslashes_and_artifacts(self):
        self.assertTrue(self.result(r"outputs\private device\session_result.json"))
        path = self.root / "artifacts" / "run" / "session_result.json"
        self.data["output_dir"] = str(path.parent)
        self.write(path=path)
        self.assertTrue(self.result("调试输出目录 artifacts/run"))

    def generic(self):
        data = copy.deepcopy(self.data)
        data.update(schema_version=3, artifact_layout="case")
        data["cases"] = data.pop("rounds")[0]["cases"]
        return data

    def test_generic_case_format_has_no_artificial_round(self):
        self.write(self.generic())
        value = self.result()
        self.assertIn("执行1", value)
        self.assertIn("失败1", value)
        self.assertIn("AssertionError", value)
        self.assertNotIn("轮次", value)
        for secret in ("secret", "private", "SECRET", str(self.root)):
            self.assertNotIn(secret, value)

    def test_generic_repeats_and_real_rounds(self):
        data = self.generic()
        data["cases"][0].update(round=1, repeat=1)
        passed = copy.deepcopy(data["cases"][0])
        passed.update(round=2, repeat=2, outcome="passed", failure=None)
        data["cases"].append(passed)
        data["summary"] = {"total": 2, "failed": 1, "passed": 1}
        self.write(data)
        value = self.result()
        self.assertIn("执行2；轮次2", value)
        self.assertIn("通过1，失败1", value)

    def test_generic_rejects_incompatible_schema_and_invalid_execution_numbers(self):
        for change in ({"schema_version": 2}, {"artifact_layout": "round"},
                       {"rounds": []}, {"cases": None}, {"summary": {"total": 2}}):
            with self.subTest(change=change):
                data = self.generic()
                data.update(change)
                self.write(data)
                self.assertEqual("", self.result())
        for key in ("round", "repeat"):
            for number in (None, True, 0, -1, 1.5, "1"):
                with self.subTest(key=key, number=number):
                    data = self.generic()
                    data["cases"][0][key] = number
                    self.write(data)
                    self.assertEqual("", self.result())

    def test_empty_generic_session_is_readable(self):
        data = self.generic()
        data.update(cases=[], summary={"total": 0}, stopped_at=None, exitstatus=None)
        self.write(data)
        self.assertIn("执行0", self.result())
        self.assertIn("会话未结束", self.result())

    def test_current_mtime_cannot_refresh_old_session(self):
        self.data["started_at"] = self.since - 1
        self.write()
        self.assertEqual("", self.result())

    def test_old_file_is_not_read(self):
        os.utime(self.path, (self.since - 1, self.since - 1))
        with patch.object(evidence.json, "loads", side_effect=AssertionError("must not decode")):
            self.assertEqual("", self.result())

    def test_malformed_and_unrelated_schema(self):
        for change in ({"schema_version": 1}, {"schema_version": True}, {"artifact_layout": "other"},
                       {"summary": {"total": 2}}, {"started_at": float("nan")},
                       {"exitstatus": "SECRET"}, {"rounds": [None]},
                       {"output_dir": str(self.root / "outputs" / "other")}):
            with self.subTest(change=change):
                data = copy.deepcopy(self.data)
                data.update(change)
                self.write(data)
                self.assertEqual("", self.result())
        self.path.write_text("not json", encoding="utf-8")
        self.assertEqual("", self.result())

    def test_no_directory_scanning_or_text_inference(self):
        with patch.object(Path, "iterdir", side_effect=AssertionError("no scan")), \
             patch.object(Path, "glob", side_effect=AssertionError("no scan")), \
             patch.object(Path, "rglob", side_effect=AssertionError("no scan")):
            self.assertEqual("", self.result("pytest passed; fixed successfully; outputs"))
            self.assertTrue(self.result())

    def test_boundaries_and_traversal(self):
        for relative in ("outside", "outputs-other", "outputs/../../outside"):
            path = self.root / relative / "session_result.json"
            data = copy.deepcopy(self.data)
            data["output_dir"] = str(path.parent)
            self.write(data, path)
            self.assertEqual("", self.result(str(path)))
        self.assertEqual("", self.result("https://example.org/outputs/run/session_result.json"))

    def test_symlink_escape(self):
        target = self.temp / "outside"
        target.mkdir()
        linked = self.root / "artifacts"
        try:
            linked.symlink_to(target, target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation unavailable")
        path = linked / "session_result.json"
        data = copy.deepcopy(self.data)
        data["output_dir"] = str(linked)
        self.write(data, path)
        self.assertEqual("", self.result(str(path)))

    def test_resolved_escape_is_rejected_before_open(self):
        original = Path.resolve

        def resolved(path, *args, **kwargs):
            if path == self.path:
                return self.root.parent / "outside" / "session_result.json"
            return original(path, *args, **kwargs)

        with patch.object(Path, "resolve", resolved), \
             patch.object(Path, "open", side_effect=AssertionError("must not open escaped path")):
            self.assertEqual("", self.result())

    def test_unfinished_and_unknown_failure_are_not_claimed_successful(self):
        self.data.update(stopped_at=None, exitstatus=None)
        self.data["rounds"][0]["cases"][0]["failure"].update(phase="SECRET_PHASE", type="SECRET_TYPE")
        self.write()
        value = self.result()
        self.assertIn("会话未结束", value)
        self.assertNotIn("SECRET", value)
        self.assertNotIn("标准异常", value)

    def test_duplicate_paths_and_read_limit(self):
        self.assertEqual(self.result(), self.result(f"{self.path}\n{self.path}\n调试输出目录 {self.path.parent}"))
        paths = []
        for index in range(8):
            path = self.root / "outputs" / str(index) / "session_result.json"
            data = copy.deepcopy(self.data)
            data["output_dir"] = str(path.parent)
            self.write(data, path)
            paths.append(str(path))
        with patch.object(evidence.json, "loads", wraps=json.loads) as loads:
            value = self.result("\n".join(paths))
        self.assertEqual(4, loads.call_count)
        self.assertEqual(4, value.count("轮次1"))

    def test_invalid_since_and_oversize(self):
        for since in (float("nan"), -1, True, "0"):
            self.assertEqual("", evidence.summary(str(self.path), self.root, since))
        self.path.write_bytes(b" " * (evidence._MAX_BYTES + 1))
        self.assertEqual("", self.result())


if __name__ == "__main__":
    unittest.main()
