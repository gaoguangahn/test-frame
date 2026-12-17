"""设备系统时间查询与校时；不管理用例的时间环境恢复。"""

import math
import time
from datetime import datetime, timezone

from ...errors import InvalidArgumentError, OperationError
from ..connection import AndroidConnection
from .base import AndroidCapability
from .settings import SettingsCapability


class ClockCapability(AndroidCapability):
    def __init__(self, connection: AndroidConnection, settings: SettingsCapability):
        super().__init__(connection)
        self.settings = settings

    def get_datetime(self, *, timeout: float = 10) -> datetime:
        """查询设备系统时间，返回带 UTC 时区的 datetime。"""
        value = self.shell_checked("date +%s", timeout=timeout).strip()
        try:
            return datetime.fromtimestamp(int(value), timezone.utc)
        except (ValueError, OverflowError, OSError) as error:
            raise OperationError(f"cannot determine device time: {value!r}") from error

    def get_auto_time(self) -> bool:
        return self.settings.get_bool("global", "auto_time")

    def set_auto_time(self, enabled: bool) -> None:
        if type(enabled) is not bool:
            raise InvalidArgumentError("enabled must be boolean")
        self.settings.put("global", "auto_time", enabled)

    def set_datetime(
        self,
        value: datetime,
        *,
        backend: str = "detector",
        timeout: float = 10,
        tolerance: float = 2,
    ) -> None:
        """设置带时区的时间，成功后保留手动校时；失败恢复原自动校时设置。

        detector 使用目标系统提供的 time_detector 手动校时命令。
        shell 显式使用 date，要求设备进程有设置时间的权限，不自动获取 root。
        """
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise InvalidArgumentError("value must be a timezone-aware datetime")
        for number, name in ((timeout, "timeout"), (tolerance, "tolerance")):
            if (
                isinstance(number, bool)
                or not isinstance(number, (int, float))
                or not math.isfinite(number)
                or number <= 0
            ):
                raise InvalidArgumentError(f"{name} must be a positive finite number")
        if backend not in ("detector", "shell"):
            raise InvalidArgumentError("backend must be detector or shell")
        epoch = value.timestamp()
        help_text = ""
        if backend == "detector":
            # Android ShellCommand 的帮助分支可以返回 -1（ADB 中为 255）。
            # 帮助只用于发现能力，校验内容；实际校时命令仍检查退出码。
            help_text = self.shell_cmd("cmd time_detector help", timeout=timeout)
            if (
                not help_text.lstrip().startswith("Time Detector (time_detector) commands:")
                or "suggest_manual_time" not in help_text
            ):
                raise OperationError(
                    "this device does not support time_detector manual time suggestions"
                )
        auto_time = self.get_auto_time()
        try:
            if auto_time:
                self.set_auto_time(False)
            if backend == "detector":
                uptime_text = self.shell_checked("cat /proc/uptime", timeout=timeout)
                try:
                    uptime = float(uptime_text.split()[0])
                    if not math.isfinite(uptime) or uptime < 0:
                        raise ValueError("invalid uptime")
                except (ValueError, IndexError) as error:
                    raise OperationError(
                        "cannot determine device elapsed realtime"
                    ) from error
                observed_at = time.monotonic()
                reference_option = (
                    "--reference_time"
                    if "--reference_time" in help_text
                    else "--elapsed_realtime"
                )
                suggestion_option = (
                    "--suggestion " if "--suggestion" in help_text else ""
                )
                command = (
                    f"cmd time_detector suggest_manual_time {suggestion_option}"
                    f"{reference_option} {round(uptime * 1000)} "
                    f"--unix_epoch_time {round(epoch * 1000)}"
                )
            else:
                observed_at = time.monotonic()
                formatted = value.astimezone(timezone.utc).strftime("%m%d%H%M%Y.%S")
                command = f"date -u -s {formatted}"
            self.shell_checked(command, timeout=timeout)
            observed = self.get_datetime(timeout=timeout).timestamp()
            expected = epoch + (time.monotonic() - observed_at)
            if abs(observed - expected) > tolerance:
                raise OperationError("device did not accept the requested system time")
        except BaseException:
            if auto_time:
                try:
                    self.set_auto_time(True)
                except Exception:
                    self.logger.exception("恢复自动校时设置失败")
            raise
