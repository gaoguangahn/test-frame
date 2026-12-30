"""设备系统时间查询与校时；不管理用例的时间环境恢复。"""

import math
import time
from datetime import datetime, timezone

from ...errors import InvalidArgumentError, OperationError
from ..connection import AndroidConnection
from .base import AndroidCapability
from .settings import SettingsCapability


class ClockCapability(AndroidCapability):
    __case_api__ = "self.device.clock"

    def __init__(self, connection: AndroidConnection, settings: SettingsCapability):
        super().__init__(connection)
        self.settings = settings

    def get_datetime(self, *, timeout: float = 10) -> datetime:
        """指定超时读取设备时间。

        返回带时区的 UTC datetime，timeout 为查询超时秒数。
        仅在需调整查询超时时使用 clock 子对象，例如 device.clock.get_datetime(timeout=5)。
        """
        value = self.shell_checked("date +%s", timeout=timeout).strip()
        try:
            return datetime.fromtimestamp(int(value), timezone.utc)
        except (ValueError, OverflowError, OSError) as error:
            raise OperationError(f"cannot determine device time: {value!r}") from error

    def get_auto_time(self) -> bool:
        """查询自动校时状态。

        返回 True 表示已开启网络自动校时。
        """
        return self.settings.get_bool("global", "auto_time")

    def set_auto_time(self, enabled: bool) -> None:
        """切换自动校时。

        enabled 必须为布尔值，True 开启，False 关闭；重新开启后实际同步可能有延迟。
        """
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
        """设置设备日期和时间。

        value 必须为带时区的 datetime，不改变手机时区。timeout 为单条命令超时，
        tolerance 为允许的读回误差，两者均为正有限秒数。
        默认 detector 使用 Android time_detector 手动校时建议；shell 使用 date 命令，
        需要设备进程具有设置时间权限，不自动获取 root，失败不自动切换后端。
        成功后自动校时保持关闭；失败恢复原自动校时设置。调用方负责恢复时间环境：
        原先自动校时的设备可在 finally 中恢复 True，实际重新同步可能有延迟；
        原先手动模式需另存原时间并考虑运行耗时。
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
