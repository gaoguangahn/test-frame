"""只对显式标记的用例使用 pytest 参数化。每次执行共享一份产物路径。"""
from __future__ import annotations

import pytest

from exfw.pytest_framework.core.artifacts import CaseArtifacts, build_case_artifacts
from exfw.pytest_framework.core.runtime import EXFW_CURRENT_ROUND_KEY, EXFW_RUN_CONFIG_KEY

CASE_ARTIFACTS_KEY = pytest.StashKey[CaseArtifacts]()
_REPEAT = "_exfw_repeat_index"


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_generate_tests(metafunc: pytest.Metafunc):
    # 在业务参数化完成后追加最后一个维度，保证同一组参数的重复执行相邻。
    yield
    mark = metafunc.definition.get_closest_marker("exfw_repeat")
    if mark is None:
        return
    if mark.kwargs or len(mark.args) != 1 or type(mark.args[0]) is not int or mark.args[0] < 1:
        raise pytest.UsageError("exfw_repeat(n) 需要一个正整数")
    if mark.args[0] > 1:
        metafunc.fixturenames.append(_REPEAT)
        metafunc.parametrize(_REPEAT, range(1, mark.args[0] + 1), ids=lambda n: f"repeat_{n:03d}")


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_protocol(item: pytest.Item) -> None:
    """setup 之前分配，保证 fixture 失败时报告和调试也能得到同一个路径。"""
    config = item.config
    run = config.stash[EXFW_RUN_CONFIG_KEY]
    nodeid = item.nodeid
    callspec = getattr(item, "callspec", None)
    repeat = callspec.params.get(_REPEAT) if callspec and item.get_closest_marker("exfw_repeat") else None
    if repeat is not None:
        # 仅移除本插件生成的最后一段，普通业务参数和原始报告 nodeid 均保留。
        suffix = f"repeat_{repeat:03d}]"
        if nodeid.endswith(f"[{suffix}"):
            nodeid = nodeid.removesuffix(f"[{suffix}")
        elif nodeid.endswith(f"-{suffix}"):
            nodeid = nodeid.removesuffix(f"-{suffix}") + "]"
    item.stash[CASE_ARTIFACTS_KEY] = build_case_artifacts(
        output_dir=run.output_dir,
        round_no=config.stash.get(EXFW_CURRENT_ROUND_KEY, None),
        nodeid=nodeid,
        repeat_no=repeat,
    )


@pytest.fixture
def case_artifacts(request: pytest.FixtureRequest) -> CaseArtifacts:
    return request.node.stash[CASE_ARTIFACTS_KEY]
