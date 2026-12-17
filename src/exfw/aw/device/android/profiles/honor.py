from dataclasses import dataclass

from . import AndroidProfile


@dataclass(frozen=True)
class HonorProfile(AndroidProfile):
    launcher_packages: tuple[str, ...] = ("com.hihonor.android.launcher",)
    ambient_lux_path: str = "/data/log/Lux"
    thermal_tool_path: str = "/system/bin/thermalTest"
