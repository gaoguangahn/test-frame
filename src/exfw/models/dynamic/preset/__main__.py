"""Run explicit device preparation without starting the test Runner."""

import argparse
import logging
import math
from pathlib import Path
import sys

from exfw.project_config import find_project_config, load_project_config
from .compilation import COMPILATION_TIMEOUT
from .service import prepare_device


def _positive_timeout(value: str) -> float:
    timeout = float(value)
    if not math.isfinite(timeout) or timeout <= 0:
        raise argparse.ArgumentTypeError("编译超时必须是有限正数（秒）。")
    return timeout


def load_main_serials(config_path: Path) -> list[str]:
    """Read only the configuration needed to select main phones."""
    config = load_project_config(config_path)
    testbeds = config.get("testbeds")
    if not isinstance(testbeds, dict) or not testbeds:
        raise ValueError("testbeds 必须是非空映射对象。")
    serials = []
    for name, bed in testbeds.items():
        if not isinstance(bed, dict):
            raise ValueError(f"testbed {name}: 必须是映射对象。")
        devices = bed.get("devices")
        if not isinstance(devices, list) or not devices or any(not isinstance(device, dict) for device in devices):
            raise ValueError(f"testbed {name}: devices 必须是非空设备列表。")
        mains = [device for device in devices if device.get("name") == "main"]
        if not mains:
            raise ValueError(f"testbed {name}: 缺少 main 设备。")
        for device in mains:
            serial = device.get("serial")
            if not isinstance(serial, str) or not serial.strip():
                raise ValueError(f"testbed {name}: main serial 必须是非空字符串。")
            serials.append(serial.strip())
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
