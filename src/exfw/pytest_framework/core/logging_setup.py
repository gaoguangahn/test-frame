from __future__ import annotations

import logging
import os
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from contextvars import ContextVar
from pathlib import Path

log_context = ContextVar("exfw_log_context", default={})


class ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        context = log_context.get()
        record.exfw_case = context.get("case", "-")
        record.exfw_round = context.get("round", "-")
        return True


class _ConsoleHandler(logging.StreamHandler):
    def __init__(self, suspend_capture: Callable[[], AbstractContextManager]):
        super().__init__()
        self.suspend_capture = suspend_capture

    def emit(self, record: logging.LogRecord) -> None:
        # pytest 默认捕获用例输出，实时日志只在写这一条时临时恢复终端。
        with self.suspend_capture():
            super().emit(record)


def configure_logging(log_dir: Path, *, console: bool = False,
                      suspend_capture: Callable[[], AbstractContextManager] = nullcontext) -> Path:
    """
    初始化框架日志。

    所有名称以 ``exfw`` 开头的 Logger，
    写入当前运行目录的日志文件；可选输出到控制台。

    Args:
        log_dir: 框架日志保存目录。

    Returns:
        日志文件路径。
    """
    log_dir.mkdir(parents=True, exist_ok=True)

    log_file = log_dir / "execution.log"

    formatter = logging.Formatter(
        fmt=("%(asctime)s.%(msecs)03d | %(levelname)-8s | round=%(exfw_round)s | case=%(exfw_case)s | %(name)s | %(message)s"),
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # 文件记录 DEBUG 及以上，便于问题排查。
    file_handler = logging.FileHandler(
        filename=log_file,
        mode="w",
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.addFilter(ContextFilter())
    file_handler.setFormatter(formatter)

    # exfw 是整个框架的日志根节点。
    framework_logger = logging.getLogger("exfw")
    framework_logger.setLevel(logging.DEBUG)

    # 防止日志继续向 root logger 传播而重复打印。
    framework_logger.propagate = False

    # 避免重复初始化导致一条日志打印多次。
    for handler in framework_logger.handlers[:]:
        framework_logger.removeHandler(handler)
        handler.close()

    if console and not os.environ.get("EXFW_RUNNER_MODE"):
        console_handler = _ConsoleHandler(suspend_capture)
        console_handler.setLevel(logging.DEBUG)
        console_handler.addFilter(ContextFilter())
        console_handler.setFormatter(formatter)
        framework_logger.addHandler(console_handler)
    framework_logger.addHandler(file_handler)

    return log_file
