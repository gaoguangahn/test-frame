"""荣耀环境模拟的单步操作；准备、验证和恢复由模型或用例编排。"""

import math
import shlex
from collections.abc import Mapping
from pathlib import Path

from ...errors import InvalidArgumentError, OperationError
from ..profiles.honor import HonorProfile
from .base import AndroidCapability


class HonorEnvironmentCapability(AndroidCapability):
    @property
    def profile(self) -> HonorProfile:
        profile = self.connection.profile
        if not isinstance(profile, HonorProfile):
            raise OperationError("environment simulation requires HonorProfile")
        return profile

    def get_mock_ambient_lux(self) -> float:
        """读取模拟文件的输入值，单位 lx；不代表真实或已生效的环境光。"""
        output = self.shell_checked(f"cat {shlex.quote(self.profile.ambient_lux_path)}")
        try:
            value = float(output.strip())
        except ValueError as error:
            raise OperationError(f"invalid mock Lux value: {output!r}") from error
        if not math.isfinite(value) or value < 0:
            raise OperationError(f"invalid mock Lux value: {output!r}")
        return value

    def set_mock_ambient_lux(self, lux: float) -> None:
        """向模拟文件写入照度，允许创建文件，不附带备份或恢复。"""
        if (isinstance(lux, bool) or not isinstance(lux, (int, float))
                or not math.isfinite(lux) or lux < 0):
            raise InvalidArgumentError("lux must be a finite nonnegative number")
        path = shlex.quote(self.profile.ambient_lux_path)
        self.shell_checked(f"printf '%s\\n' {shlex.quote(str(lux))} > {path}")

    def push_thermal_test(self, local_path: str | Path | None = None) -> None:
        """推送温控工具；权限设置和测试环境准备由调用方执行。"""
        source = Path(local_path) if local_path is not None else (
            Path(__file__).resolve().parents[1] / "resources" / "honor" / "thermalTest"
        )
        if not source.is_file():
            raise InvalidArgumentError(f"thermal test tool not found: {source}")
        self.connection.adb.push(str(source), self.profile.thermal_tool_path)

    def set_mock_temperatures(self, values: Mapping[int, int]) -> None:
        """仅执行温控工具；传入传感器编号到工具原始整数值的映射。"""
        if not isinstance(values, Mapping) or not values:
            raise InvalidArgumentError("temperatures must be a nonempty mapping")
        if any(type(key) is not int or key < 0 or type(value) is not int
               for key, value in values.items()):
            raise InvalidArgumentError("sensor IDs must be nonnegative integers; values must be integers")
        arguments = " ".join(f"{sensor} {value}" for sensor, value in values.items())
        self.shell_checked(f"{shlex.quote(self.profile.thermal_tool_path)} {arguments}")
