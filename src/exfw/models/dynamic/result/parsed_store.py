"""单个 pytest 子任务的设备级解析结果，集中并发合并和原子写入。"""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from threading import RLock

from exfw.common.json_file import atomic_write_json
from exfw.project_config import directory_name
from .models import ParsedCase, ParsedResults, ParsedRound

PARSED_FILENAME = "parsed_results.json"


def parsed_result_path(directory: Path, filename: str) -> Path:
    """解析文件始终放在对应测试床的会话目录中。"""
    if Path(directory_name(filename)).suffix.lower() != ".json":
        raise ValueError("解析结果文件名需要以 .json 结尾")
    return directory / filename


class ParsedResultStore:
    def __init__(self, output_dir: Path, local_run_id: str):
        self.path = Path(output_dir) / PARSED_FILENAME
        self._lock = RLock()
        self._commit(ParsedResults(local_run_id=local_run_id))

    @staticmethod
    def write(path: Path, candidate: ParsedResults) -> None:
        """在线增量保存和离线整床重算使用相同的文件格式。"""
        rounds = [
            {**vars(group), "cases": [vars(case) for case in group.cases]}
            for group in candidate.rounds
        ]
        atomic_write_json(path, {**vars(candidate), "rounds": rounds})

    def _commit(self, candidate: ParsedResults):
        self.write(self.path, candidate)
        self.data = candidate

    def update(self, context: dict, log_results: list, trace_results: list):
        with self._lock:
            number = context["round"]
            rounds = self.data.rounds.copy()
            index = next((i for i, group in enumerate(rounds) if group.round == number), len(rounds))
            if index == len(rounds):
                rounds.append(ParsedRound(round=number))
            group = rounds[index]
            if context.get("case") == "__round_logs__":
                rounds[index] = replace(group, round_logs=deepcopy(log_results))
            else:
                record = ParsedCase(case_id=context["case_id"], nodeid=context["nodeid"],
                                    case_name=context["case"], log_results=deepcopy(log_results),
                                    trace_results=deepcopy(trace_results))
                cases = [case for case in group.cases if case.case_id != record.case_id]
                cases.append(record)
                rounds[index] = replace(group, cases=cases)
            self._commit(replace(self.data, rounds=rounds))
