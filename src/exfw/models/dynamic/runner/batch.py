"""在启动 pytest 前核对各测试床的主设备，并确定本批次的目录。"""
from datetime import datetime
from pathlib import Path, PureWindowsPath
import re

import adbutils

from exfw.pytest_framework.core.path import safe_path_name


def read_main_build(serial: str) -> tuple[str, str]:
    # 只读两个系统属性，不在 runner 父进程初始化 UI 驱动。
    device = adbutils.adb.device(serial)
    model = device.shell("getprop ro.product.model", timeout=10).strip()
    version = device.shell("getprop ro.build.display.id", timeout=10).strip()
    if not model or not version:
        raise ValueError(f"型号={model!r}，版本={version!r}")
    return model, version


def common_main_build(main_devices: dict[str, str]) -> tuple[str, str]:
    builds = {}
    for bed, serial in main_devices.items():
        try:
            builds[bed] = read_main_build(serial)
        except (adbutils.AdbError, OSError, ValueError) as error:
            raise ValueError(f"无法读取测试床 {bed} 主设备 {serial} 的型号和版本：{error}") from error

    if len(set(builds.values())) != 1:
        details = "；".join(
            f"{bed} ({main_devices[bed]})：{model} / {version}"
            for bed, (model, version) in builds.items()
        )
        raise ValueError(f"同一批次的主设备必须具有相同型号和版本，请分开运行：{details}")
    return next(iter(builds.values()))


def _device_path_part(value: str) -> str:
    part = safe_path_name(re.sub(r"[\x00-\x1f]", "_", value))
    return f"_{part}" if PureWindowsPath(part).is_reserved() else part


def batch_directory(parent: Path, model: str, version: str, name: str | None) -> Path:
    label = name or _device_path_part(version)
    return parent / _device_path_part(model) / f"{label}_{datetime.now():%Y%m%d_%H%M%S}"
