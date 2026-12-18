"""为需要真机的模型注入设备和步骤。设备连接由测试会话统一释放。"""

from collections.abc import Iterator, Mapping

import pytest

from exfw.aw.device import AdbDriver
from .base_case import BaseTestCase
from .step import Step


class DeviceCase(BaseTestCase):
    devices: Mapping[str, AdbDriver]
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

    @pytest.fixture(autouse=True)
    def _inject_device_context(self, devices: Mapping[str, AdbDriver]) -> Iterator[None]:
        if not devices:
            pytest.fail("设备用例需要配置设备，请用 --testbed NAME 选择测试床。", pytrace=False)
        self.devices = devices
        try:
            yield
        finally:
            del self.devices
