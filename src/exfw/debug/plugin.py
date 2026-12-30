"""通过 -p exfw.debug.plugin 启用。首次失败后结束调度，正常执行资源清理。"""

import logging

import pytest

from exfw.pytest_framework.fixtures.artifacts import CASE_ARTIFACTS_KEY
from exfw.pytest_framework.core.path import safe_path_name
from exfw.pytest_framework.core.runtime import EXFW_RUN_CONFIG_KEY

from .capture import capture_scene

log = logging.getLogger(__name__)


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
    if devices is None and report.when == "setup":
        # 同作用域的依赖可能在 funcargs 填完前失败。只借用本用例已解析的设备，
        # 不调用 getfixturevalue，以免为取证连接设备或取到其他目录的覆盖值。
        request = getattr(item, "_request", None)
        fixture = getattr(request, "_fixture_defs", {}).get("devices")
        if fixture is not None and fixture.cached_result is not None:
            devices = fixture.cached_result[0]
    config = item.config.stash.get(EXFW_RUN_CONFIG_KEY, None)
    if not devices or config is None:
        return

    artifacts = item.stash[CASE_ARTIFACTS_KEY]
    # 动态模型复用本次主设备现场。即使抓图失败也不再尝试未遮挡的截图。
    report.exfw_debug_scene = {}
    for index, role in enumerate(devices, 1):
        try:
            directory = artifacts.case_dir / "debug"
            if config.artifact_layout == "case":
                artifacts.directories["debug_dir"] = directory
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
