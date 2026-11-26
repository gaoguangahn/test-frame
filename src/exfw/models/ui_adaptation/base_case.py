"""在一个 pytest 用例内巡检一个应用。"""

from collections.abc import Callable, Iterator, Mapping

import pytest

from exfw.aw.ai import AgentResult, DeviceAgent
from exfw.aw.device import AdbDriver
from exfw.pytest_framework import BaseTestCase, Step

from .exploration.runner import run_inspection


class UiAdaptationCase(BaseTestCase):
    """子类定义同类应用共用的巡检目标，每个测试方法指定一个应用。"""

    inspection_goals: tuple[str, ...] = ()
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
        """按需为巡检设备取得 Agent。"""
        return self._device_agent_factory(self.device)

    @pytest.fixture(autouse=True)
    def _inject_device_context(
        self,
        devices: Mapping[str, AdbDriver],
        device_agent_factory: Callable[[AdbDriver], DeviceAgent],
    ) -> Iterator[None]:
        if not devices:
            pytest.fail("UI 适配巡检需要配置设备，请用 --testbed NAME 选择测试床。", pytrace=False)

        self.devices = devices
        self._device_agent_factory = device_agent_factory
        try:
            yield
        finally:
            del self._device_agent_factory

    def inspect_app(
        self,
        package: str,
        *,
        notes: str = "",
        model: str | None = None,
        max_turns: int = 100,
        timeout: float = 180,
    ) -> list[AgentResult]:
        """按顺序完成应用巡检，max_turns 和 timeout 分别用于每个目标。"""
        return run_inspection(
            self.ai, package, self.inspection_goals, self.case_artifacts.case_dir,
            notes=notes, model=model,
            max_turns=max_turns, timeout=timeout,
        )
