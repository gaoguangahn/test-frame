"""在线巡检在每个目标内去重，用单个后台线程逐张审核和落盘。"""

from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from exfw.common.json_file import atomic_write_json

from ..controls import ControlSnapshot
from .dedup import GoalReview
from .reviewer import ImageReviewer


class ReviewSession:
    def __init__(self, case_dir: Path):
        self.case_dir = case_dir
        self.reviewer = ImageReviewer()
        self.report = {"model": self.reviewer.model_name, "images": []}
        self.output = case_dir / "visual_review.json"
        atomic_write_json(self.output, self.report)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.jobs: list[Future] = []
        # 后台线程按入队顺序处理，每个目标有独立的代表图。
        self._goal_index: int | None = None
        self._goal: GoalReview | None = None

    def add(self, goal_index: int, path: Path, snapshot: ControlSnapshot | None) -> None:
        self.jobs.append(self.worker.submit(self._review, goal_index, path, snapshot))

    def _review(self, goal_index: int, path: Path, snapshot: ControlSnapshot | None) -> None:
        if self._goal is None or goal_index != self._goal_index:
            self._goal_index = goal_index
            self._goal = GoalReview(self.case_dir, self.reviewer)
        row = self._goal.review(path, snapshot)
        self.report["images"].append(row)
        atomic_write_json(self.output, self.report)

    def close(self) -> None:
        self.worker.shutdown(wait=True)
        for job in self.jobs:
            job.result()
