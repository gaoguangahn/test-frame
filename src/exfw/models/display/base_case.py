"""显示模型入口：复用通用上下文，按用例生命周期组装和清理辅助能力。"""

from collections.abc import Iterator
from contextlib import ExitStack

import pytest

from exfw.pytest_framework import DeviceCase

from .capture import DisplayLogs
from .device import DisplayScenarios
from .preset import DisplayConfig


class DisplayCase(DeviceCase):
    display: DisplayScenarios
    display_logs: DisplayLogs
    display_config: DisplayConfig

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
