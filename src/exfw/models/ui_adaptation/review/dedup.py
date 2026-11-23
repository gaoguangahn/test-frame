"""在同一目标内只审核不同的界面。"""

from pathlib import Path

from ..controls import ControlSnapshot, control_similarity
from .reviewer import ImageReviewer

CONTROL_SIMILARITY_THRESHOLD = 0.94


class GoalReview:
    def __init__(self, case_dir: Path, reviewer: ImageReviewer):
        self.case_dir = case_dir
        self.reviewer = reviewer
        self.representatives: list[tuple[ControlSnapshot, str]] = []

    def review(self, path: Path, snapshot: ControlSnapshot | None) -> dict:
        image = path.relative_to(self.case_dir).as_posix()
        representative = None
        best_similarity = CONTROL_SIMILARITY_THRESHOLD
        if snapshot is not None and snapshot.controls:
            for previous, candidate in self.representatives:
                similarity = control_similarity(previous, snapshot)
                if similarity > best_similarity:
                    representative, best_similarity = candidate, similarity
        if representative is not None:
            return {"image": image, "duplicate_of": representative}

        row = self.reviewer.review(path) | {"image": image}
        if snapshot is not None and snapshot.controls and "verdict" in row:
            self.representatives.append((snapshot, image))
        return row
