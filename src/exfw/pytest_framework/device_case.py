"""为需要真机的模型注入设备和步骤。设备连接由测试会话统一释放。"""

from collections.abc import Iterator, Mapping
from typing import Generic, Never

import pytest
from typing_extensions import TypeVar

from exfw.aw.device import AdbDriver
from .base_case import BaseTestCase
from .step import Step


# 默认只返回原始驱动，覆写 device 的模型可声明自己的包装类型。
_WrappedDevice = TypeVar("_WrappedDevice", default=Never, covariant=True)


class DeviceCase(BaseTestCase, Generic[_WrappedDevice]):
    devices: Mapping[str, AdbDriver]
    step = staticmethod(Step)

    @property
    def device(self) -> AdbDriver | _WrappedDevice:
        """取得用例主设备。

        优先返回 main，否则返回唯一配置的 AdbDriver。多机用 self.devices["角色名"]；
        多台设备且无 main 时，访问此属性会失败。模型可覆写此属性提供自己的设备包装。
        """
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
