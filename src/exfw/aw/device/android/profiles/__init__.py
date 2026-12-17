"""Android 操作参数；调用方可以选择设备对应的厂商配置。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AndroidProfile:
    launcher_packages: tuple[str, ...] = ("com.android.launcher3",)
    control_x_ratio: float = 0.8
    notification_x_ratio: float = 0.2
    panel_end_ratio: float = 0.15
    brightness_max: int = 255
