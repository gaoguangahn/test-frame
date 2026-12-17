from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

import pytest

from exfw.aw.device import AdbDriver, DeviceType
from exfw.aw.device.errors import DeviceUnavailableError
from exfw.pytest_framework.core.device_session import DeviceSession
from exfw.pytest_framework.core.runtime import DeviceSpec


@dataclass(frozen=True)
class _ConnectionFailure:
    message: str
    cause: Exception


class TestbedDevices(Mapping[str, AdbDriver]):
    """按角色保留设备驱动或连接失败，访问失败的角色时抛出诊断。"""

    def __init__(self, devices: dict[str, AdbDriver | _ConnectionFailure]):
        self._devices = devices

    def __getitem__(self, name: str) -> AdbDriver:
        device = self._devices[name]
        if isinstance(device, _ConnectionFailure):
            raise DeviceUnavailableError(device.message) from device.cause
        return device

    def __iter__(self) -> Iterator[str]:
        return iter(self._devices)

    def __len__(self) -> int:
        return len(self._devices)

    def __contains__(self, name: object) -> bool:
        return name in self._devices


def _to_device_type(driver_name: str) -> DeviceType:
    """将 YAML 的 driver 字段转换为设备类型枚举。"""
    normalized_name = driver_name.strip().lower()

    try:
        return DeviceType(normalized_name)
    except ValueError as error:
        supported_drivers = ", ".join(device_type.value for device_type in DeviceType)
        raise ValueError(
            f"不支持的设备驱动类型：{driver_name}；当前支持：{supported_drivers}"
        ) from error


@pytest.fixture(scope="session")
def device_specs(run_config) -> tuple[DeviceSpec, ...]:
    """获取本次执行选中的设备静态配置，不会连接设备。"""
    return run_config.device_specs


@pytest.fixture(scope="session")
def device_session() -> Iterator[DeviceSession]:
    """本次 Pytest 会话拥有设备集合，并在结束时逐台释放。"""
    session = DeviceSession()

    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="session")
def devices(
    device_session: DeviceSession,
    device_specs: tuple[DeviceSpec, ...],
) -> TestbedDevices:
    """逐台连接测试床设备，独立保存每台设备的连接结果。"""
    logger = logging.getLogger("exfw.fixture.devices")
    planned = [(spec, _to_device_type(spec.driver)) for spec in device_specs]
    entries: dict[str, AdbDriver | _ConnectionFailure] = {}

    for spec, device_type in planned:
        try:
            entries[spec.name] = device_session.connect(
                name=spec.name,
                serial=spec.serial,
                device_type=device_type,
                model=spec.model,
            )
        except (ConnectionError, DeviceUnavailableError) as error:
            message = f"设备 {spec.name}（{spec.serial}）连接失败：{error}"
            entries[spec.name] = _ConnectionFailure(message, error)
            logger.warning("%s", message)

    return TestbedDevices(entries)
