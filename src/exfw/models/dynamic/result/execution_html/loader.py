"""读取 runner 和每个 pytest session 的结果；设备缺失不影响其他设备。"""
from dataclasses import dataclass, field
from pathlib import Path

from ..reader import iter_batch_sessions, iter_session_cases, load_task_result


@dataclass
class DeviceResult:
    serial: str
    testbed: str
    status: str
    directory: Path | None
    task: dict
    session: dict | None
    cases: list[dict] = field(default_factory=list)


@dataclass
class ExecutionData:
    root: Path
    task: dict
    devices: list[DeviceResult]


def load_execution_data(root: str | Path) -> ExecutionData:
    root = Path(root).expanduser().resolve()
    task = load_task_result(root)
    devices = []
    for item, directory, result in iter_batch_sessions(root, task):
        session = result.session_data if result else None
        devices.append(DeviceResult(
            serial=str(item.get("main_serial") or (result and result.main_serial) or "未知设备"),
            testbed=str(item.get("testbed") or "—"),
            status=str(item.get("status") or "unknown"),
            directory=directory,
            task=item,
            session=session,
            cases=list(iter_session_cases(session)) if session else [],
        ))
    return ExecutionData(root=root, task=task, devices=devices)
