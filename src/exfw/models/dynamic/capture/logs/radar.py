"""雷达采集窗口只属于当前用例。"""
import time
from pathlib import Path

from exfw.aw.device import AdbCommands


_REMOTE = "/data/log/jank/bd/actionstats.bd"


def reset_radar(adb: AdbCommands) -> float:
    adb.shell_checked("dumpsys jank -cbd")
    return time.monotonic()


def collect_radar(adb: AdbCommands, directory: Path, started: float) -> Path:
    previous = adb.stat(_REMOTE)
    adb.shell_checked("dumpsys jank -sbd")
    for _ in range(8):
        info = adb.stat(_REMOTE)
        if info.size > 0 and (info.mtime, info.size) != (previous.mtime, previous.size):
            elapsed = int(time.monotonic() - started)
            path = directory / f"actionstats_{elapsed}.txt"
            adb.pull(_REMOTE, str(path))
            if path.stat().st_size != info.size:
                raise RuntimeError("雷达文件拉取不完整")
            return path
        time.sleep(1)
    raise RuntimeError("未生成本次雷达文件")
