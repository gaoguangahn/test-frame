"""通用模型在公共设备基类上提供可选的 AI 执行入口。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from exfw.pytest_framework import DeviceCase

if TYPE_CHECKING:
    from exfw.aw.ai import DeviceAgent


class GenericCase(DeviceCase):
    @pytest.fixture(autouse=True)
    def _inject_ai_context(self, request: pytest.FixtureRequest):
        self._request = request
        try:
            yield
        finally:
            del self._request

    @property
    def ai(self) -> DeviceAgent:
        """仅实际使用 self.ai 时加载运行期 AI 工厂。"""
        factory = self._request.getfixturevalue("device_agent_factory")
        return factory(self.device)
