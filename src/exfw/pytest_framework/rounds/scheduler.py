from __future__ import annotations

import logging
from types import MethodType

import pytest

from ..core.runtime import (
    EXFW_CURRENT_ROUND_KEY,
    EXFW_RUN_CONFIG_KEY,
    ROUND_TASK_RUNNER_KEY,
)
from .runner import RoundTaskRunner
from .tasks import RoundContext, RoundTask


def _reset_round_item(item: pytest.Item) -> None:
    """pytest 重跑会重建 fixture 请求，但保留了报告片段和绑定的用例实例。"""
    item._report_sections.clear()
    if not isinstance(item, pytest.Function) or not isinstance(item.parent, pytest.Class):
        return
    previous = getattr(item, "_instance", None)
    if not isinstance(previous, item.parent.obj):
        return
    # 让 pytest 按原有方式创建新实例。只重绑原实例的方法，保留插件包装和类方法。
    method = item.obj
    del item._instance
    if isinstance(method, MethodType) and method.__self__ is previous:
        item.obj = MethodType(method.__func__, item.instance)


class RoundSchedulerPlugin:
    """负责多轮执行以及 round 级采集生命周期管理。"""

    def __init__(self) -> None:
        self._logger = logging.getLogger("exfw.round_scheduler")

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtestloop(self, session: pytest.Session) -> bool | None:
        """仅在 RunConfig 指定轮数时接管 pytest 默认循环。"""
        config = session.config
        rounds = config.stash[EXFW_RUN_CONFIG_KEY].rounds
        if rounds is None:
            return None

        run_config = config.stash[EXFW_RUN_CONFIG_KEY]
        task_runner: RoundTaskRunner = config.stash[ROUND_TASK_RUNNER_KEY]
        # 只继承收集阶段的属性，record_property 和步骤记录属于单次执行。
        collected_properties = {
            item: [pair for pair in item.user_properties if pair[0] != "exfw_round"]
            for item in session.items
        }

        try:
            for round_no in range(1, rounds + 1):
                if session.shouldstop:
                    break

                config.stash[EXFW_CURRENT_ROUND_KEY] = round_no

                context = RoundContext(
                    run_config=run_config,
                    round_no=round_no,
                    rounds=rounds,
                )

                self._logger.info(
                    "========== Round %03d/%03d 开始 ==========", round_no, rounds
                )

                started_tasks: list[RoundTask] = []

                try:
                    # 1. 执行所有 round 前置任务。
                    started_tasks = task_runner.before_round(context)

                    # 2. 执行本轮完整测试套。
                    for index, item in enumerate(session.items):
                        if session.shouldstop:
                            break

                        if round_no > 1:
                            _reset_round_item(item)
                        item.user_properties = [*collected_properties[item], ("exfw_round", round_no)]

                        if index + 1 < len(session.items):
                            next_item = session.items[index + 1]
                        else:
                            # 每轮最后一个 case 后只保留 session fixture，
                            # 先让 function/class/module fixture 完成 teardown，
                            # 再进入 RoundTask.after_round()。
                            next_item = session

                        config.hook.pytest_runtest_protocol(
                            item=item, nextitem=next_item
                        )

                        if session.shouldfail:
                            raise session.Failed(session.shouldfail)

                        if session.shouldstop:
                            raise session.Interrupted(session.shouldstop)

                except Exception:
                    self._logger.exception("Round 执行异常：round=%03d", round_no)
                    raise

                finally:
                    try:
                        # 正常完成本轮时，最后一个 case 的 next_item=session
                        # 已完成这一步；这里基本为空操作。
                        #
                        # 若本轮提前结束，则兜底清理仍活跃的非 session fixture。
                        session._setupstate.teardown_exact(session)
                    finally:
                        task_runner.after_round(
                            context=context, started_tasks=started_tasks
                        )

                    self._logger.info(
                        "========== Round %03d/%03d 结束 ==========", round_no, rounds
                    )

        finally:
            # 所有 round 的 after_round 都完成后，最后再 teardown session fixture。
            session._setupstate.teardown_exact(None)

        return True
