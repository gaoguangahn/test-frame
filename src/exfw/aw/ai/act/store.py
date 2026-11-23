"""一个用例的 act 执行轨迹与回放录制，按执行会话隔离。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from exfw.common.json_file import atomic_write_json

_VERSION = 1


def act_key(instruction: str, occurrence: int) -> str:
    digest = hashlib.sha256(instruction.encode("utf-8")).hexdigest()
    return f"{digest}:{occurrence}"


class CaseActStore:
    """每轮用例首次使用时加载，逐个 act 原子写回。"""

    def __init__(self, path: Path, nodeid: str, round_no: int, *, session_id: str):
        self.path = path
        self.nodeid = nodeid
        self.round_no = round_no
        self.session_id = session_id
        self._acts: dict[str, dict] | None = None

    def get_recording(self, key: str) -> dict | None:
        recording = self._load().get(key, {}).get("recording")
        if isinstance(recording, dict) and type(recording.get("round")) is int:
            return recording
        return None

    def save_act(self, key: str, instruction: str, execution: dict, *,
                 recording: dict | None = None, invalidate_recording: bool = False) -> None:
        acts = self._load()
        entry = dict(acts.get(key, {}))
        entry["instruction"] = instruction
        entry["runs"] = entry.get("runs", {}) | {str(self.round_no): execution}
        if recording is not None:
            entry["recording"] = recording | {"round": self.round_no}
        elif invalidate_recording:
            entry.pop("recording", None)

        updated = acts | {key: entry}
        atomic_write_json(self.path, {"version": _VERSION, "session_id": self.session_id,
                                      "nodeid": self.nodeid, "acts": updated})
        self._acts = updated

    def _load(self) -> dict[str, dict]:
        if self._acts is None:
            self._acts = self._read()
        return self._acts

    def _read(self) -> dict[str, dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError, RecursionError):
            return {}
        # 调试输出目录会复用，只有同一 pytest 会话的录制才能参与回放。
        if (not isinstance(data, dict) or data.get("version") != _VERSION
                or data.get("nodeid") != self.nodeid or data.get("session_id") != self.session_id):
            return {}
        acts = data.get("acts")
        if not isinstance(acts, dict):
            return {}
        return {key: entry for key, entry in acts.items()
                if isinstance(entry, dict) and isinstance(entry.get("runs"), dict)}
