"""Run explicit device preparation without starting the test Runner."""

import argparse
import logging
import math
from pathlib import Path
import sys

from pydantic import Field

from exfw.project_config import ConfigModel, DirectoryName, NonBlank, ProjectConfig, find_project_config, load_project_config
from .compilation import COMPILATION_TIMEOUT
from .service import prepare_device


def _positive_timeout(value: str) -> float:
    timeout = float(value)
    if not math.isfinite(timeout) or timeout <= 0:
        raise argparse.ArgumentTypeError("编译超时必须是有限正数（秒）。")
    return timeout


class PresetDevice(ConfigModel, frozen=True):
    name: NonBlank
    serial: NonBlank
    driver: NonBlank | None = None
    model: NonBlank | None = None


class PresetBed(ConfigModel, frozen=True):
    devices: list[PresetDevice] = Field(min_length=1)


class PresetProject(ProjectConfig, frozen=True):
    testbeds: dict[DirectoryName, PresetBed] = Field(min_length=1)


def load_main_serials(config_path: Path) -> list[str]:
    """预置只用设备角色和序列号，按测试床顺序对主设备去重。"""
    config = load_project_config(config_path, PresetProject)
    serials = []
    for name, bed in config.testbeds.items():
        mains = [device.serial for device in bed.devices if device.name == "main"]
        if len(mains) != 1:
            raise ValueError(f"testbeds.{name}.devices 必须包含一个 main 设备")
        serials.append(mains[0])
    return list(dict.fromkeys(serials))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="独立设备预置：系统配置、编译优化、统一重启及属性检查。执行前请手工打开待测 APP。")
    parser.add_argument("--project-config", help="项目 YAML 路径；默认向上查找 project.yaml。")
    parser.add_argument("--compilation-timeout", type=_positive_timeout, default=COMPILATION_TIMEOUT,
                        help="单台设备编译命令超时秒数，默认 1800。")
    args = parser.parse_args(argv)
    try:
        config_path = Path(args.project_config) if args.project_config else find_project_config(Path.cwd())
        serials = load_main_serials(config_path)
    except Exception as error:
        print(f"[device-preset] 配置错误：{error}", file=sys.stderr)
        return 2

    logger = logging.getLogger("exfw.device_preset")
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    previous_level, previous_propagate = logger.level, logger.propagate
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(handler)
    try:
        logger.info("开始预置 config=%s main_devices=%s", config_path, serials)
        for serial in serials:
            prepare_device(serial, logger=logger, compilation_timeout=args.compilation_timeout)
        logger.info("全部设备预置完成")
        return 0
    except Exception as error:
        logger.error("预置失败，停止后续设备：%s", error)
        return 1
    except KeyboardInterrupt:
        logger.warning("预置已中断")
        return 130
    finally:
        logger.removeHandler(handler)
        handler.close()
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate


if __name__ == "__main__":
    raise SystemExit(main())
