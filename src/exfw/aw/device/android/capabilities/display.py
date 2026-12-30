"""亮度与显示方向；不包含显示设置页面或实际光学测量。"""

import math
import re
import time

from ...errors import InvalidArgumentError, OperationError
from ...types import Orientation
from ..connection import AndroidConnection
from .base import AndroidCapability
from .settings import SettingsCapability


class DisplayCapability(AndroidCapability):
    __case_api__ = "self.device.display"

    _orientations = (
        Orientation.NATURAL,
        Orientation.LEFT,
        Orientation.UPSIDE_DOWN,
        Orientation.RIGHT,
    )

    def __init__(self, connection: AndroidConnection, settings: SettingsCapability):
        super().__init__(connection)
        self.settings = settings

    def get_brightness(self) -> int:
        """读取亮度档位。

        返回系统整数档位，不直接表示亮度百分比、实测 nit 或自动亮度下的实际背光。
        """
        return self.settings.get_int("system", "screen_brightness")

    def set_brightness(self, value: int) -> None:
        """写入亮度档位。

        value 必须为整数，默认范围 0–255，上限由设备 profile.brightness_max 决定。
        不切换自动亮度。临时固定亮度前保存原档位和自动模式，结束时先恢复档位，再恢复自动模式。
        """
        maximum = self.connection.profile.brightness_max
        if type(value) is not int or not 0 <= value <= maximum:
            raise InvalidArgumentError(
                f"brightness must be an integer between 0 and {maximum}"
            )
        self.settings.put("system", "screen_brightness", value)

    def get_auto_brightness(self) -> bool:
        """读取自动亮度状态。

        返回 True 表示已开启自动亮度。
        """
        return self.settings.get_bool("system", "screen_brightness_mode")

    def set_auto_brightness(self, enabled: bool) -> None:
        """切换自动亮度。

        enabled 必须为布尔值，True 开启，False 关闭。临时修改后恢复原设置。
        """
        if type(enabled) is not bool:
            raise InvalidArgumentError("enabled must be boolean")
        self.settings.put("system", "screen_brightness_mode", enabled)

    def get_orientation(self) -> Orientation:
        """查询屏幕方向。

        返回默认屏幕相对自然方向的 Orientation 枚举，不依赖 UIAutomator deviceInfo RPC。
        """
        output = self.shell_checked("dumpsys input")
        rotation = None
        for line in output.splitlines():
            if "Viewport" not in line or not re.search(r"\bdisplayId\s*=\s*0\b", line):
                continue
            match = re.search(r"\borientation\s*=\s*(\d+)\b", line)
            if match:
                rotation = int(match[1])
                break
        if rotation is None:
            match = re.search(
                r"^\s*SurfaceOrientation\s*:\s*(\d+)\s*$", output, re.MULTILINE
            )
            if match:
                rotation = int(match[1])
        if rotation is None or not 0 <= rotation < len(self._orientations):
            raise OperationError(
                "cannot determine default display orientation from dumpsys input"
            )
        return self._orientations[rotation]

    def set_orientation(
        self, orientation: Orientation | str, *, timeout: float = 10
    ) -> None:
        """锁定屏幕方向。

        Orientation 从 exfw.aw.device 导入，支持 NATURAL、LEFT、UPSIDE_DOWN、RIGHT。
        timeout 为等待生效的正秒数，例如 device.set_orientation(Orientation.LEFT)。
        临时修改前保存方向和自动旋转模式，结束时恢复；软件旋转不能替代实际旋转或折叠设备。
        """
        try:
            target = Orientation(orientation)
        except (ValueError, TypeError) as error:
            raise InvalidArgumentError("invalid display orientation") from error
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise InvalidArgumentError("timeout must be a positive finite number")
        self.shell_checked(
            f"wm user-rotation lock {self._orientations.index(target)}", timeout=timeout
        )
        deadline = time.monotonic() + timeout
        while True:
            if self.get_orientation() == target:
                self.connection.refresh_screen_size()
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OperationError(f"display did not rotate to {target.value}")
            time.sleep(min(0.1, remaining))

    def get_auto_rotation(self) -> bool:
        """读取自动旋转状态。

        返回 True 表示允许自动旋转。
        """
        return self.settings.get_bool("system", "accelerometer_rotation")

    def set_auto_rotation(self, enabled: bool) -> None:
        """切换自动旋转。

        enabled 必须为布尔值，True 解除锁定，False 锁定当前实际方向。
        临时修改前保存方向和旋转模式，结束时恢复。软件旋转不能替代实际旋转或折叠设备。
        """
        if type(enabled) is not bool:
            raise InvalidArgumentError("enabled must be boolean")
        command = (
            "wm user-rotation free"
            if enabled
            else f"wm user-rotation lock {self._orientations.index(self.get_orientation())}"
        )
        self.shell_checked(command)
        self.settings.put("system", "accelerometer_rotation", enabled)
        self.connection.refresh_screen_size()
