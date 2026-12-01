"""在一个 pytest 用例内巡检一个应用。"""

from collections.abc import Callable, Iterator, Mapping, Sequence

import pytest

from exfw.aw.ai import AgentResult, DeviceAgent
from exfw.aw.device import AdbDriver
from exfw.pytest_framework import BaseTestCase, Step

from .exploration.runner import run_inspection


class UiAdaptationCase(BaseTestCase):
    """子类定义同类应用共用的目标，各测试方法可指定自己的目标。"""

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
        goals: Sequence[str] | None = None,
        model: str | None = None,
        max_turns: int = 100,
        timeout: float = 180,
    ) -> list[AgentResult]:
        """按顺序执行目标，每个目标使用独立的轮数和超时预算。"""
        return run_inspection(
            self.ai, package, self.inspection_goals if goals is None else goals, self.case_artifacts.case_dir,
            model=model, max_turns=max_turns, timeout=timeout,
        )
