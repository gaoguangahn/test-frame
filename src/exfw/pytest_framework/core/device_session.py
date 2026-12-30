"""Pytest 会话拥有的单设备驱动集合；设备层只提供单台连接与释放。"""

import logging
from logging import Logger

from exfw.aw.device import AdbDriver, DeviceType


class DeviceSession:
    # 只有已实现连接的驱动可用于测试床。
    _drivers_by_type = {DeviceType.ADB: AdbDriver}

    @classmethod
    def driver_type(cls, name: str) -> DeviceType:
        normalized = name.strip().lower()
        for kind in cls._drivers_by_type:
            if kind.value == normalized:
                return kind
        supported = ", ".join(kind.value for kind in cls._drivers_by_type)
        raise ValueError(f"不支持的设备驱动类型：{name!r}；当前支持：{supported}")

    def __init__(self, logger: Logger | None = None):
        self.logger = logger or logging.getLogger("exfw.DeviceSession")
        self._drivers: dict[str, AdbDriver] = {}

    def connect(
        self,
        serial: str,
        *,
        name: str | None = None,
        device_type: DeviceType = DeviceType.ADB,
        model: str | None = None,
    ) -> AdbDriver:
        if not serial:
            raise ValueError("serial 不能为空")
        driver = self._drivers_by_type.get(device_type)
        if driver is None:
            raise ValueError(f"不支持的设备类型: {device_type}")
        if serial not in self._drivers:
            self._drivers[serial] = driver.connect(
                serial=serial, model=model, logger=self.logger,
            )
        self.logger.info("设备连接成功: %s / %s", name or serial, serial)
        return self._drivers[serial]

    def close(self) -> None:
        """一台释放失败也继续释放其他设备。"""
        drivers, self._drivers = self._drivers, {}
        for serial, driver in drivers.items():
            try:
                driver.close()
            except Exception:
                self.logger.exception("关闭设备实例失败: %s", serial)
