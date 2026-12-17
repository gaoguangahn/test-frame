"""每个 pytest 会话共用一个执行日志，文件专用消息不再传播到终端。"""
from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

failure_logger = logging.getLogger("exfw.pytest.failure")


def configure_logging(log_dir: Path) -> tuple[Path, Callable[[], None]]:
    """收集本次会话的标准日志，实时终端显示交给 pytest。"""
    log_dir.mkdir(parents=True, exist_ok=True)

    log_file = log_dir / "execution.log"

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(
        filename=log_file,
        mode="w",
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)

    root = logging.getLogger()
    root_level = root.level
    failure_propagate = failure_logger.propagate
    root.setLevel(min(root_level, logging.DEBUG))
    root.addHandler(file_handler)

    # 第三方设备库默认只记录告警，保留调用方显式设置的级别。
    quieted_loggers = []
    for name in ("uiautomator2", "adbutils"):
        dependency = logging.getLogger(name)
        if dependency.level == logging.NOTSET:
            dependency.setLevel(logging.WARNING)
            quieted_loggers.append(dependency)

    # pytest 已经向终端展示失败报告，此处只补写到运行日志。
    failure_logger.propagate = False
    failure_logger.addHandler(file_handler)

    def close() -> None:
        root.removeHandler(file_handler)
        root.setLevel(root_level)
        for dependency in quieted_loggers:
            dependency.setLevel(logging.NOTSET)
        failure_logger.removeHandler(file_handler)
        failure_logger.propagate = failure_propagate
        file_handler.close()

    return log_file, close
