"""Pytest 会话拥有的单设备驱动集合；设备层只提供单台连接与释放。"""

import logging
from logging import Logger

from exfw.aw.device import AdbDriver, DeviceType


class DeviceSession:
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
        if device_type != DeviceType.ADB:
            raise ValueError(f"不支持的设备类型: {device_type}")
        if serial not in self._drivers:
            # 测试会话显式保留原有资源、唤醒及服务准备流程。
            self._drivers[serial] = AdbDriver.connect(
                serial=serial, model=model, logger=self.logger, prepare=True,
            )
        self.logger.info("设备连接成功: %s / %s", name or serial, serial)
        return self._drivers[serial]

    def close(self) -> None:
        """一台释放失败也继续释放其他设备；正常结束不深度清理手机服务。"""
        drivers, self._drivers = self._drivers, {}
        for serial, driver in drivers.items():
            try:
                driver.close()
            except Exception:
                self.logger.exception("关闭设备实例失败: %s", serial)
