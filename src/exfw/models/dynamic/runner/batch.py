"""在启动 pytest 前核对各测试床的主设备，仅用于任务元数据与上传校验。"""
import adbutils

from exfw.pytest_framework.core.runtime import DeviceSpec


def read_main_build(spec: DeviceSpec) -> tuple[str, str]:
    device = adbutils.adb.device(spec.serial)
    model = (spec.model or "").strip() or device.shell("getprop ro.product.model", timeout=10).strip()
    version = device.shell("getprop ro.build.display.id", timeout=10).strip()
    if not model:
        raise ValueError("主设备型号为空")
    return model, version


def read_batch_builds(main_devices: dict[str, DeviceSpec]) -> dict[str, tuple[str, str]]:
    builds = {}
    for bed, spec in main_devices.items():
        try:
            builds[bed] = read_main_build(spec)
        except (adbutils.AdbError, OSError, ValueError) as error:
            raise ValueError(f"无法读取测试床 {bed} 主设备 {spec.serial} 的型号和版本：{error}") from error
    return builds
