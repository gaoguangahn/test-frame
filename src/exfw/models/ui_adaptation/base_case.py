"""在一个 pytest 用例内巡检一个应用。"""

import pytest

from exfw.agent import AgentResult
from exfw.models.generic import GenericCase

from .inspection import run_inspection


class UiAdaptationCase(GenericCase):
    """子类定义同类应用共用的巡检目标，每个测试方法指定一个应用。"""

    inspection_goals: tuple[str, ...] = ()

    @pytest.fixture(autouse=True)
    def _configure_ui_review(self, pytestconfig: pytest.Config) -> None:
        self._ui_review = pytestconfig.getoption("--ui-review", default=False)

    def inspect_app(
        self,
        package: str,
        *,
        notes: str = "",
        model: str | None = None,
        review: bool = False,
        max_turns: int = 40,
        timeout: float = 180,
    ) -> list[AgentResult]:
        """按顺序完成应用巡检，max_turns 和 timeout 分别用于每个目标。"""
        return run_inspection(
            self.ai, package, self.inspection_goals, self.case_artifacts.case_dir,
            notes=notes, model=model, review=self._ui_review or review,
            max_turns=max_turns, timeout=timeout,
        )
