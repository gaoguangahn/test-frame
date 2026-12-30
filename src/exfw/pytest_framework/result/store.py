"""单 session 结果存储，统一串行合并并原子写入，支持业务扩展先于 pytest report。"""
from __future__ import annotations

import threading
import time
from copy import deepcopy
from dataclasses import asdict, replace
from typing import Any

import pytest

from exfw.common.json_file import atomic_write_json
from exfw.pytest_framework.core.runtime import EXFW_RUN_CONFIG_KEY
from .models import CaseResult, SessionResult


def _merge(original: dict, values: dict) -> dict:
    """只复制被更新的分支，避免落盘失败时污染上一版结果。"""
    result = original.copy()
    for key, value in values.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def _case_fields(case: CaseResult, *, flat: bool) -> dict[str, Any]:
    fields = vars(case).copy()
    for key in ("round", "repeat"):
        if not flat or fields[key] is None:
            del fields[key]
    return fields


class SessionResultStore:
    """data 和 get_case 返回只读快照。各级扩展默认随下一次提交落盘。"""

    def __init__(self, run_config):
        self.path = run_config.output_dir / "session_result.json"
        self._lock = threading.RLock()
        layout = getattr(run_config, "artifact_layout", "round")
        if layout not in ("round", "case"):
            raise ValueError(f"未知结果布局：{layout}")
        self.data = SessionResult(
            testbed=run_config.testbed_name, config_path=str(run_config.config_path),
            output_dir=str(run_config.output_dir), artifact_layout=layout,
            started_at=time.time(), devices=[asdict(device) for device in run_config.device_specs],
            schema_version=3 if layout == "case" else 2, task_id=getattr(run_config, "task_id", ""),
            summary={"total": 0, "passed": 0, "failed": 0, "skipped": 0, "error": 0},
        )
        self._positions: dict[tuple[int | None, str, int | None], int] = {}

    def initialize(self):
        """在执行前创建可读取的空 session。"""
        with self._lock:
            self._commit(self.data)

    def _serialized(self, session=None) -> dict[str, Any]:
        # 嵌套的步骤、附件和扩展已经是 JSON 数据，无需逐项递归拷贝。
        session = self.data if session is None else session
        data = {k: v for k, v in vars(session).items()
                if k not in ("round_extensions", "cases", "extensions", "task_id")}
        if session.artifact_layout == "case":
            data["extensions"] = session.extensions
            data["cases"] = [_case_fields(case, flat=True) for case in session.cases]
            data["task_id"] = session.task_id
        else:
            data["rounds"] = [
                {"round": group.round, "cases": [_case_fields(case, flat=False) for case in group.cases],
                 "extensions": group.extensions}
                for group in session.rounds
            ]
            data["extensions"] = session.extensions
        return data

    def _commit(self, candidate: SessionResult, *, flush: bool = True) -> None:
        # 立即保存失败时，保留包含此前暂存更新的快照。
        if flush:
            atomic_write_json(self.path, self._serialized(candidate))
        self.data = candidate

    def get_case(self, round_no: int | None, case_id: str, *, repeat: int | None = None) -> CaseResult | None:
        with self._lock:
            position = self._positions.get((round_no, case_id, repeat))
            return None if position is None else self.data.cases[position]

    def _change_case(self, round_no, case_id, nodeid, repeat, change, *, flush: bool):
        with self._lock:
            if self.data.artifact_layout == "round" and round_no is None:
                raise ValueError("按轮保存的会话需要轮次编号")
            cases = self.data.cases.copy()
            candidate = replace(self.data, cases=cases)
            key = (round_no, case_id, repeat)
            position = self._positions.get(key, len(cases))
            if position == len(cases):
                if round_no is not None and round_no not in candidate.round_extensions:
                    candidate.round_extensions = {**candidate.round_extensions, round_no: {}}
                previous = CaseResult(case_id, nodeid, nodeid.split("::")[-1], round=round_no, repeat=repeat)
                current = change(previous)
                cases.append(current)
            else:
                previous = cases[position]
                if nodeid and previous.nodeid != nodeid:
                    raise ValueError(f"同轮用例 ID 冲突：{case_id}")
                current = cases[position] = change(previous)
            if current.outcome != previous.outcome:
                candidate.summary = self.data.summary.copy()
                for outcome, delta in ((previous.outcome, -1), (current.outcome, 1)):
                    if outcome != "pending":
                        candidate.summary["total"] += delta
                        category = outcome if outcome in ("passed", "failed", "skipped") else "error"
                        candidate.summary[category] += delta
            self._commit(candidate, flush=flush)
            self._positions[key] = position

    def set_case(self, round_no: int | None, result: CaseResult):
        # 隔离调用方持有的步骤等可变字段，先到的扩展优先于报告中的同名字段。
        current = deepcopy(result)
        current.round = round_no

        def apply_report(previous):
            current.extensions = (_merge(current.extensions, previous.extensions)
                                  if current.extensions else previous.extensions)
            return current

        self._change_case(round_no, current.case_id, current.nodeid, current.repeat, apply_report, flush=True)

    def update_case_extension(self, round_no: int | None, case_id: str, nodeid: str, namespace: str, value: dict,
                              *, repeat: int | None = None, flush: bool = False):
        self._change_case(round_no, case_id, nodeid, repeat,
                          lambda case: replace(case, extensions=_merge(case.extensions, {namespace: value})),
                          flush=flush)

    def update_round_extension(self, round_no: int, namespace: str, value: dict, *, flush: bool = False):
        with self._lock:
            if self.data.artifact_layout != "round" or round_no is None:
                raise ValueError("轮级结果需要按轮保存的会话和轮次编号")
            rounds = self.data.round_extensions.copy()
            rounds[round_no] = _merge(rounds.get(round_no, {}), {namespace: value})
            self._commit(replace(self.data, round_extensions=rounds), flush=flush)

    def update_extension(self, name: str, value: dict, *, flush: bool = False):
        with self._lock:
            extensions = _merge(self.data.extensions, {name: value})
            self._commit(replace(self.data, extensions=extensions), flush=flush)

    def finish(self, exitstatus: int):
        with self._lock:
            stopped_at = time.time()
            self._commit(replace(self.data, stopped_at=stopped_at, duration=stopped_at - self.data.started_at,
                                 exitstatus=int(exitstatus)))


SESSION_RESULT_KEY: pytest.StashKey[SessionResultStore] = pytest.StashKey()


def get_session_result_store(config: pytest.Config) -> SessionResultStore:
    store = config.stash.get(SESSION_RESULT_KEY, None)
    if store is None:
        store = SessionResultStore(config.stash[EXFW_RUN_CONFIG_KEY])
        config.stash[SESSION_RESULT_KEY] = store
    return store
