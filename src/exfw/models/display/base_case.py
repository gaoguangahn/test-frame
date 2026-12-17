"""显示模型入口：复用通用上下文，按用例生命周期组装和清理辅助能力。"""

from collections.abc import Iterator, Mapping
from contextlib import ExitStack

import pytest

from exfw.aw.device import AdbDriver
from exfw.models.generic import GenericCase

from .capture import DisplayLogs
from .device import DisplayScenarios
from .preset import DisplayConfig


class DisplayCase(GenericCase):
    display: DisplayScenarios
    display_logs: DisplayLogs
    display_config: DisplayConfig

    @pytest.fixture(autouse=True)
    def _inject_device_context(self, devices: Mapping[str, AdbDriver]) -> Iterator[None]:
        """复用通用设备选择，显示模型仅注入设备，不请求 AI 工厂 fixture。"""
        if not devices:
            pytest.fail("显示用例需要配置设备，请用 --testbed NAME 选择测试床。", pytrace=False)
        self.devices = devices
        try:
            yield
        finally:
            del self.devices

    @pytest.fixture(autouse=True)
    def _inject_display_context(self, _inject_device_context, _inject_common_context) -> Iterator[None]:
        device = self.device
        self.display = DisplayScenarios(device)
        self.display_logs = DisplayLogs(device.serial, self.case_artifacts.case_dir / "display", self.test_logger)
        self.display_config = DisplayConfig(device)
        with ExitStack() as cleanup:
            cleanup.callback(self.display_logs.stop)
            cleanup.callback(self.display_config.close)
            yield
