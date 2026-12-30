"""通用设备配置。运行时只接收校验后的 DeviceSpec。"""
from __future__ import annotations

from pydantic import Field, field_validator

from exfw.project_config import ConfigModel, DirectoryName, NonBlank, ProjectConfig
from .device_session import DeviceSession
from .runtime import DeviceSpec


class DeviceConfig(ConfigModel, frozen=True):
    name: NonBlank
    serial: NonBlank
    driver: NonBlank
    model: NonBlank | None = None

    @field_validator("driver")
    @classmethod
    def supported_driver(cls, value: str) -> str:
        return DeviceSession.driver_type(value).value


class Testbed(ConfigModel, frozen=True):
    devices: list[DeviceConfig] = Field(min_length=1)

    @field_validator("devices")
    @classmethod
    def unique_devices(cls, devices: list[DeviceConfig]) -> list[DeviceConfig]:
        for attr in ("name", "serial"):
            seen = set()
            for device in devices:
                value = getattr(device, attr)
                if value in seen:
                    raise ValueError(f"同一测试床的设备 {attr} 重复：{value}")
                seen.add(value)
        return devices

    @property
    def specs(self) -> tuple[DeviceSpec, ...]:
        return tuple(DeviceSpec(**d.model_dump()) for d in self.devices)


class TestbedConfig(ProjectConfig, frozen=True):
    testbeds: dict[DirectoryName, Testbed] = Field(default_factory=dict)

    def select_bed(self, requested: str | None, *, required: bool) -> str | None:
        if requested is not None:
            if requested not in self.testbeds:
                raise ValueError(f"测试床不存在：{requested}，可用测试床：{', '.join(self.testbeds) or '无'}")
            return requested
        if not required:
            return None
        if len(self.testbeds) == 1:
            return next(iter(self.testbeds))
        if not self.testbeds:
            raise ValueError("设备用例需要在项目配置中定义测试床。")
        raise ValueError("请通过 --testbed NAME 选择测试床。可选测试床 " + ", ".join(self.testbeds))
