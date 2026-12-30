"""显示模型按用例管理主设备的显示配置。"""

from collections.abc import Iterator
from contextlib import closing

import pytest

from exfw.pytest_framework import DeviceCase

from .preset import DisplayConfig


class DisplayCase(DeviceCase):
    display_config: DisplayConfig

    @pytest.fixture(autouse=True)
    def _inject_display_context(self, _inject_device_context) -> Iterator[None]:
        with closing(DisplayConfig(self.device)) as self.display_config:
            yield
