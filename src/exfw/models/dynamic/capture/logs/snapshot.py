"""内存与 IO 快照。多节点按原顺序合并，只写入读取成功的内容。"""
import time
from pathlib import Path

from exfw.aw.device import AdbCommands


_IO_NODES = (
    "/proc/iomeasure/io_fs_scatter",
    "/proc/iomeasure/io_blk_scatter",
    "/proc/iomeasure/io_blk_sched_scatter",
    "/proc/iomeasure/io_scsi_scatter",
    "/proc/iomeasure/io_scsi_sched_scatter",
    "/proc/iomeasure/io_pagecache",
)
_MEMORY_NODES = (
    "/proc/meminfo", "/proc/vmstat", "/proc/pressure/memory", "/dev/memcg/memory.psi_health_info",
)


def _read_nodes(adb: AdbCommands, nodes: tuple[str, ...]) -> tuple[str, list[str]]:
    result = adb.shell_result("cat " + " ".join(nodes), timeout=5)
    # Shell v1 的 output 混合了正常数据和错误，只有命令成功时才可用。
    if result.returncode or result.stderr:
        error = result.stderr.strip() or f"cat 退出码 {result.returncode}"
        return result.stdout.rstrip(), [error]
    return (result.stdout or result.output).rstrip(), []


def reset_io_measure(adb: AdbCommands) -> None:
    adb.shell_checked("echo 1 > /proc/iomeasure/reset")


def collect_snapshot(adb: AdbCommands, name: str, directory: Path, stage: str) -> tuple[Path, list[str]]:
    errors = []
    if name == "dumpsys_meminfo":
        path = directory / "DumpsysMeminfo.txt"
        text = adb.shell_checked("dumpsys -t 25 meminfo", timeout=30)
    elif name == "io_stat":
        path = directory / f"io_stat_{stage}_{int(time.time())}.txt"
        text = adb.shell_checked("cat /sys/block/sda/stat", timeout=20)
    elif name == "proc_memory":
        path = directory / f"proc_memory_{stage}.txt"
        text, errors = _read_nodes(adb, _MEMORY_NODES)
    elif name == "io_measure":
        path = directory / "io_measure.txt"
        text, errors = _read_nodes(adb, _IO_NODES)
    else:
        raise ValueError(f"未知快照：{name}")

    if not text:
        raise RuntimeError("；".join(errors) or "设备返回空快照")
    path.write_text(text + "\n", encoding="utf-8")
    return path, errors
