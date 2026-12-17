"""通用设备用例，复用 pytest 的设备、步骤和 AI fixture。"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping

import pytest
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from exfw.aw.ai import DeviceAgent
from exfw.aw.device import AdbDriver
from exfw.pytest_framework import BaseTestCase, Step


class GenericCase(BaseTestCase):
    """使用 ADB 和可选 AI 操作设备的通用测试基类。"""

    devices: Mapping[str, AdbDriver]
    _device_agent_factory: Callable[[AdbDriver], DeviceAgent]

    step = staticmethod(Step)

    @property
    def device(self) -> AdbDriver:
        """优先使用 main，单设备测试可直接使用唯一配置的设备。"""
        if "main" in self.devices:
            return self.devices["main"]
        if len(self.devices) == 1:
            return next(iter(self.devices.values()))
        pytest.fail(
            "当前测试床包含多台设备且没有 main，请在用例中通过 self.devices[NAME] 指定设备。",
            pytrace=False,
        )

    @property
    def ai(self) -> DeviceAgent:
        """按需为当前主设备创建 AI 操作入口。"""
        return self._device_agent_factory(self.device)

    @pytest.fixture(autouse=True)
    def _inject_device_context(
        self,
        devices: Mapping[str, AdbDriver],
        device_agent_factory: Callable[[AdbDriver], DeviceAgent],
    ) -> Iterator[None]:
        if not devices:
            pytest.fail("通用设备用例需要配置设备，请用 --testbed NAME 选择测试床。", pytrace=False)

        self.devices = devices
        self._device_agent_factory = device_agent_factory
        try:
            yield
        finally:
            del self._device_agent_factory
