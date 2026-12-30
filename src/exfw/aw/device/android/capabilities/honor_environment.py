"""荣耀环境模拟的单步操作；准备、验证和恢复由模型或用例编排。"""

import math
import shlex
from collections.abc import Mapping
from pathlib import Path

from ...errors import InvalidArgumentError, OperationError
from ..profiles.honor import HonorProfile
from .base import AndroidCapability


class HonorEnvironmentCapability(AndroidCapability):
    __case_api__ = "self.device.environment"

    @property
    def profile(self) -> HonorProfile:
        """读取厂商环境配置。

        返回 HonorProfile，不支持的设备配置抛出 OperationError。
        """
        profile = self.connection.profile
        if not isinstance(profile, HonorProfile):
            raise OperationError("environment simulation requires HonorProfile")
        return profile

    def get_mock_ambient_lux(self) -> float:
        """读取模拟照度。

        返回模拟文件的输入值，单位 lx；不代表真实环境光，也不能据此判断显示算法已经生效。
        """
        output = self.shell_checked(f"cat {shlex.quote(self.profile.ambient_lux_path)}")
        try:
            value = float(output.strip())
        except ValueError as error:
            raise OperationError(f"invalid mock Lux value: {output!r}") from error
        if not math.isfinite(value) or value < 0:
            raise OperationError(f"invalid mock Lux value: {output!r}")
        return value

    def set_mock_ambient_lux(self, lux: float) -> None:
        """写入模拟照度。

        lux 为非负有限数值，单位 lx。允许创建模拟文件，不自动备份或恢复。
        调用方保存并恢复原输入，使用算法日志另行确认生效。恢复原值不等于退出模拟，
        退出真实传感器模拟须按目标设备机制执行。
        """
        if (isinstance(lux, bool) or not isinstance(lux, (int, float))
                or not math.isfinite(lux) or lux < 0):
            raise InvalidArgumentError("lux must be a finite nonnegative number")
        path = shlex.quote(self.profile.ambient_lux_path)
        self.shell_checked(f"printf '%s\\n' {shlex.quote(str(lux))} > {path}")

    def push_thermal_test(self, local_path: str | Path | None = None) -> None:
        """部署温控模拟工具。

        省略 local_path 推送内置程序，也可传电脑端工具路径。
        调用方预先准备设备权限、可执行权限、测试环境和恢复流程。
        """
        source = Path(local_path) if local_path is not None else (
            Path(__file__).resolve().parents[1] / "resources" / "honor" / "thermalTest"
        )
        if not source.is_file():
            raise InvalidArgumentError(f"thermal test tool not found: {source}")
        self.connection.adb.push(str(source), self.profile.thermal_tool_path)

    def set_mock_temperatures(self, values: Mapping[int, int]) -> None:
        """注入温度值。

        values 必须为非空映射，例如 {29: 25000}；键为非负整数传感器编号，值为工具原始整数。
        仅执行温控工具，调用前须部署工具并准备可执行权限。不同设备编号和原始单位不能直接复用。
        恢复温度注入、服务状态和工具文件由用例负责，结束设备连接不会自动恢复。
        """
        if not isinstance(values, Mapping) or not values:
            raise InvalidArgumentError("temperatures must be a nonempty mapping")
        if any(type(key) is not int or key < 0 or type(value) is not int
               for key, value in values.items()):
            raise InvalidArgumentError("sensor IDs must be nonnegative integers; values must be integers")
        arguments = " ".join(f"{sensor} {value}" for sensor, value in values.items())
        self.shell_checked(f"{shlex.quote(self.profile.thermal_tool_path)} {arguments}")
