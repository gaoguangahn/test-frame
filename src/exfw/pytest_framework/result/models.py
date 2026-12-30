"""pytest 结果数据结构；业务模型数据只放在 extensions 中。"""
from dataclasses import dataclass, field
from typing import Any


@dataclass
class CaseResult:
    case_id: str
    nodeid: str
    case_name: str
    outcome: str = "pending"
    duration: float = 0.0
    started_at: float | None = None
    stopped_at: float | None = None
    longrepr: str | None = None
    failure: dict[str, Any] | None = None
    steps: list[dict[str, Any]] = field(default_factory=list)
    artifacts: dict[str, str] = field(default_factory=dict)
    time_source: str | None = None
    time_context: dict[str, Any] | None = None
    extensions: dict[str, Any] = field(default_factory=dict)
    round: int | None = None
    repeat: int | None = None


@dataclass
class RoundResult:
    round: int
    cases: list[CaseResult] = field(default_factory=list)
    extensions: dict[str, Any] = field(default_factory=dict)


@dataclass
class SessionResult:
    testbed: str | None
    config_path: str
    output_dir: str
    artifact_layout: str
    started_at: float
    devices: list[dict[str, Any]] = field(default_factory=list)
    stopped_at: float | None = None
    duration: float | None = None
    exitstatus: int | None = None
    schema_version: int = 2
    summary: dict[str, int] = field(default_factory=dict)
    extensions: dict[str, Any] = field(default_factory=dict)
    cases: list[CaseResult] = field(default_factory=list)
    task_id: str = ""
    round_extensions: dict[int, dict[str, Any]] = field(default_factory=dict)

    @property
    def rounds(self) -> list[RoundResult]:
        """按轮次首次出现的顺序分组，保留只有轮扩展的空轮。"""
        groups = {number: RoundResult(number, extensions=extensions)
                  for number, extensions in self.round_extensions.items()}
        for case in self.cases:
            if case.round is not None:
                groups[case.round].cases.append(case)
        return list(groups.values())
