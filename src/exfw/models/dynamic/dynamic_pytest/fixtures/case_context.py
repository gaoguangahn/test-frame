from __future__ import annotations

from typing import Any

import pytest

from exfw.pytest_framework.core.artifacts import CaseArtifacts
from exfw.pytest_framework.core.runtime import RunConfig


@pytest.fixture(scope="function")
def dynamic_case_context(
    request: pytest.FixtureRequest,
    run_config: RunConfig,
    case_artifacts: CaseArtifacts,
) -> dict[str, Any]:
    """本次用例的身份和动作快照，供采集、解析及可选上传共用。"""

    return {
        "task_id": run_config.task_id,
        "round": case_artifacts.round_no,
        "case": request.node.name,
        "nodeid": request.node.nodeid,
        "case_id": case_artifacts.case_id,
        "step": "__case__",
    }
