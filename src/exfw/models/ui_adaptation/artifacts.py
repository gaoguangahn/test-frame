"""把每个目标的实际观察和截图关联到当前轮次的用例目录。"""

from collections.abc import Callable
from pathlib import Path

from exfw.aw.ai.observation import Screen
from exfw.common.json_file import atomic_write_json

from .controls import ControlSnapshot, control_snapshot


class InspectionArtifacts:
    def __init__(self, case_dir: Path, package: str, serial: str, notes: str, goals: tuple[str, ...]):
        self.case_dir = case_dir
        self.goals = [{"goal": goal, "status": "pending", "observations": []} for goal in goals]
        self.data = {"package": package, "serial": serial, "notes": notes, "goals": self.goals}
        self._previous_screenshot: dict[int, ControlSnapshot | None] = {}

    def record_observation(self, index: int, screen: Screen, image: bytes | None, error: str | None,
                           *, on_saved: Callable[[Path, ControlSnapshot | None], None] | None = None) -> None:
        observation = screen.describe() | {"screen_size": screen.size}
        if image is not None:
            path = Path("screens") / f"goal_{index + 1:03d}" / f"{screen.id}.jpg"
            destination = self.case_dir / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(image)
            observation["screenshot"] = path.as_posix()
            snapshot = control_snapshot(observation)
            previous = self._previous_screenshot.get(index)
            observation["controls_changed"] = (
                snapshot.controls != previous.controls if snapshot is not None and previous is not None else None
            )
            self._previous_screenshot[index] = snapshot
            if on_saved is not None:
                on_saved(destination, snapshot)
        else:
            observation["screenshot_error"] = error
        self.goals[index]["observations"].append(observation)

    def save(self) -> None:
        atomic_write_json(self.case_dir / "exploration.json", self.data)
