"""通过 -p exfw.debug.plugin 启用。首次失败后结束调度，正常执行资源清理。"""

import logging

import pytest

from exfw.pytest_framework.core.artifacts import build_case_artifacts
from exfw.pytest_framework.core.path import safe_path_name
from exfw.pytest_framework.core.runtime import EXFW_CURRENT_ROUND_KEY, EXFW_RUN_CONFIG_KEY

from .capture import capture_scene

log = logging.getLogger(__name__)


_ACTIVE_DEVICES = pytest.StashKey()


@pytest.hookimpl(hookwrapper=True)
def pytest_fixture_setup(fixturedef, request):
    # 依赖 devices 的 fixture 可能在 pytest 填完 item.funcargs 前失败。
    # 只借用已创建的对象，绝不为抓取失败现场而连接设备。
    outcome = yield
    if fixturedef.argname == "devices" and outcome.excinfo is None:
        stash = request.config.stash
        stash[_ACTIVE_DEVICES] = outcome.get_result()
        request.addfinalizer(lambda: stash.__delitem__(_ACTIVE_DEVICES))


def pytest_configure(config):
    config.option.maxfail = 1


@pytest.hookimpl(hookwrapper=True, trylast=True)
def pytest_runtest_makereport(item, call):
    # 内层包装器先拿到报告，早于动态模型失败处理和 fixture 清理。
    outcome = yield
    report = outcome.get_result()
    if not report.failed or report.when not in ("setup", "call"):
        return
    devices = item.funcargs.get("devices")
    if devices is None and "devices" in item.fixturenames:
        devices = item.config.stash.get(_ACTIVE_DEVICES, None)
    config = item.config.stash.get(EXFW_RUN_CONFIG_KEY, None)
    if not devices or config is None:
        return

    artifacts = build_case_artifacts(
        output_dir=config.output_dir, nodeid=item.nodeid,
        round_no=item.config.stash.get(EXFW_CURRENT_ROUND_KEY, 1),
    )
    # 动态模型复用本次主设备现场。即使抓图失败也不再尝试未遮挡的截图。
    report.exfw_debug_scene = {}
    for index, role in enumerate(devices, 1):
        try:
            directory = artifacts.case_dir / "debug"
            if len(devices) > 1:
                directory /= f"{index}_{safe_path_name(role)}"
            scene = capture_scene(devices[role], directory, role, report.when)
            if role == "main":
                primary = {k: scene[k] for k in ("package", "activity") if scene.get(k)}
                if "screenshot" in scene:
                    primary["screenshot"] = str((directory / scene["screenshot"]).relative_to(config.output_dir))
                report.exfw_debug_scene = primary
        except Exception as error:
            log.warning("调试现场采集失败，保留原始异常：%s %s", role, type(error).__name__)
