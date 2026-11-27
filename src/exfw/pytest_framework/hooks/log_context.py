"""记录用例开始和 pytest 失败报告。"""
import logging

import pytest

from exfw.pytest_framework.core.logging_setup import failure_logger

logger = logging.getLogger(__name__)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_protocol(item: pytest.Item) -> None:
    path, separator, test_name = item.nodeid.partition("::")
    logger.info("开始用例 %s%s%s", path.rsplit("/", 1)[-1], separator, test_name)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if not report.failed:
        return

    details = [report.longreprtext]
    captured_streams = (f"Captured stdout {report.when}", f"Captured stderr {report.when}")
    details.extend(f"{name}\n{content}" for name, content in report.sections if name in captured_streams)
    failure_logger.error(
        "用例失败，阶段=%s，nodeid=%s\n%s", report.when, report.nodeid, "\n".join(details)
    )


def pytest_collectreport(report: pytest.CollectReport) -> None:
    if report.failed:
        failure_logger.error("收集用例失败，nodeid=%s\n%s", report.nodeid, report.longreprtext)
