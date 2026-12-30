from __future__ import annotations

import pytest

from exfw.pytest_framework.core.runtime import EXFW_CURRENT_ROUND_KEY


@pytest.fixture(scope="function")
def current_round(pytestconfig: pytest.Config) -> int | None:
    """普通会话没有轮号，启用轮次分组时从 1 开始。"""
    return pytestconfig.stash.get(EXFW_CURRENT_ROUND_KEY, None)
