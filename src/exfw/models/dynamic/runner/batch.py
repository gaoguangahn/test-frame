"""在启动 pytest 前核对各测试床的主设备，并确定本批次的目录。"""
from datetime import datetime
from pathlib import Path, PureWindowsPath
import re

import adbutils

from exfw.pytest_framework.core.path import safe_path_name
from exfw.pytest_framework.core.runtime import DeviceSpec


def read_main_build(spec: DeviceSpec) -> tuple[str, str]:
    device = adbutils.adb.device(spec.serial)
    model = (spec.model or "").strip() or device.shell("getprop ro.product.model", timeout=10).strip()
    version = device.shell("getprop ro.build.display.id", timeout=10).strip()
    if not model:
        raise ValueError("主设备型号为空")
    return model, version


def read_batch_builds(main_devices: dict[str, DeviceSpec], name: str | None) -> dict[str, tuple[str, str]]:
    builds = {}
    for bed, spec in main_devices.items():
        try:
            builds[bed] = read_main_build(spec)
        except (adbutils.AdbError, OSError, ValueError) as error:
            raise ValueError(f"无法读取测试床 {bed} 主设备 {spec.serial} 的型号和版本：{error}") from error

    if not name and (len(set(builds.values())) != 1 or any(not version for _, version in builds.values())):
        details = "；".join(
            f"{bed} ({main_devices[bed].serial})：{model} / {version or '未知版本'}"
            for bed, (model, version) in builds.items()
        )
        raise ValueError(f"自动命名要求主设备型号一致且具有相同的非空版本；可设置 runner.name 合并运行：{details}")
    return builds


def _device_path_part(value: str) -> str:
    part = safe_path_name(re.sub(r"[\x00-\x1f]", "_", value))
    return f"_{part}" if PureWindowsPath(part).is_reserved() else part


def batch_directory(parent: Path, model: str, version: str, name: str | None) -> Path:
    label = name or _device_path_part(version)
    return parent / _device_path_part(model) / f"{label}_{datetime.now():%Y%m%d_%H%M%S}"
