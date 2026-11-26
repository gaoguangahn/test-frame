"""按控件快照匹配同一目标内的代表图。"""

from .controls import ControlSnapshot

CONTROL_SIMILARITY_THRESHOLD = 0.94


class ScreenshotDeduplicator:
    """每个目标使用一个实例，由调用方登记可作为代表的图片。"""

    def __init__(self) -> None:
        self._representatives: list[tuple[ControlSnapshot, str]] = []

    def find_duplicate(self, snapshot: ControlSnapshot | None) -> str | None:
        if snapshot is None or not snapshot.controls:
            return None

        representative = None
        best_similarity = CONTROL_SIMILARITY_THRESHOLD
        for previous, candidate in self._representatives:
            if previous.location != snapshot.location:
                continue
            # 交集和并集都按出现次数计数，保留重复控件。
            common = (previous.controls & snapshot.controls).total()
            total = (previous.controls | snapshot.controls).total()
            similarity = common / total
            if similarity > best_similarity:
                representative, best_similarity = candidate, similarity
        return representative

    def add_representative(self, image: str, snapshot: ControlSnapshot | None) -> None:
        if snapshot is not None and snapshot.controls:
            self._representatives.append((snapshot, image))
