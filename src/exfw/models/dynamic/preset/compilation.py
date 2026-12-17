"""Explicit, serial-scoped background DEX optimization."""

import logging

from .adb import Adb

COMPILATION_TIMEOUT = 1800.0


def optimize_compilation(sn: str, logger=None, *, timeout: float = COMPILATION_TIMEOUT) -> None:
    """Wait for bg-dexopt-job to return; do not launch apps or reboot."""
    logger = logger if logger is not None else logging.getLogger(__name__)
    logger.info("SN=%s compile optimization: begin", sn)
    output = Adb(sn).shell(["pm", "bg-dexopt-job"], "compile optimization", timeout=timeout)
    logger.info("SN=%s compile optimization completed: %s", sn, output)
