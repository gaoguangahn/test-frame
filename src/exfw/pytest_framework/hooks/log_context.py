"""每个失败阶段在发生处记一次摘要和短堆栈，终端源码展示交由 pytest。"""
import logging

import pytest

from exfw.pytest_framework.core.failure import summary
from exfw.pytest_framework.core.time_context import CASE_TIME_CONTEXT_ATTR
from exfw.pytest_framework.core.logging_setup import failure_logger
from exfw.pytest_framework.core.runtime import EXFW_CURRENT_ROUND_KEY
from exfw.pytest_framework.result.store import SESSION_RESULT_KEY

logger = logging.getLogger("exfw.case")


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_protocol(item: pytest.Item) -> None:
    # 多轮调度会重用同一 item，不能把上一轮步骤带入下一轮。
    item._exfw_steps = []
    if hasattr(item, CASE_TIME_CONTEXT_ATTR):
        delattr(item, CASE_TIME_CONTEXT_ATTR)
    number = item.config.stash.get(EXFW_CURRENT_ROUND_KEY, None)
    if number is None:
        logger.info("[CASE] %s", item.nodeid)
    else:
        logger.info("[CASE] 第 %s 轮 %s", number, item.nodeid)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if not report.failed:
        return
    logger.error("[FAIL] %s | %s", report.nodeid,
                 summary(getattr(report, "exfw_failure", None)) or report.when)
    streams = (f"Captured stdout {report.when}", f"Captured stderr {report.when}")
    details = [getattr(report, "exfw_short", None) or report.longreprtext]
    details.extend(f"{name}\n{content}" for name, content in report.sections if name in streams)
    failure_logger.error("%s", "\n".join(details))


def pytest_collectreport(report: pytest.CollectReport) -> None:
    if report.failed:
        failure_logger.error("收集用例失败，nodeid=%s\n%s", report.nodeid, report.longreprtext)


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    store = session.config.stash.get(SESSION_RESULT_KEY, None)
    if store:
        counts = store.data.summary
        failure_logger.info("测试结束 exit=%s 总计=%s 通过=%s 失败=%s 跳过=%s 异常=%s",
            int(exitstatus), *(counts.get(k, 0) for k in ("total", "passed", "failed", "skipped", "error")))
