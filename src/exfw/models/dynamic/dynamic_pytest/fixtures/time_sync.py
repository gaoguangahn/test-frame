from __future__ import annotations

import logging
import re
import time

import pytest

from exfw.aw.device import AdbCommands
from exfw.pytest_framework.core.time_context import (
    CaseTimeContext,
    set_case_time_context,
)

from ...capture.service import DynamicModelCaptureService

DEVICE_REALTIME_ESTIMATED = "device_realtime_estimated"


def capture_android_device_time_context(adb: AdbCommands) -> CaseTimeContext:
    """采样一次 Android 设备 wall-clock 和 PC wall-clock 的 offset。

    该函数只在用例开始时调用一次，后续用 PC 时间加 offset 估算设备时间，
    避免每个 step/trace start/stop 都访问 ADB。
    """

    pc_before = time.time()
    device_time = _read_android_realtime(adb)
    pc_after = time.time()

    pc_mid = (pc_before + pc_after) / 2
    offset_seconds = device_time - pc_mid

    return CaseTimeContext(
        time_source=DEVICE_REALTIME_ESTIMATED,
        offset_seconds=offset_seconds,
        device_serial=adb.serial,
    )


def _read_android_realtime(adb: AdbCommands) -> float:
    output = adb.shell_checked("date +%s.%N", timeout=5).strip()

    match = re.search(r"(\d+)(?:\.(\d+))?", output)
    if not match:
        raise RuntimeError(f"无法解析设备时间输出：serial={adb.serial}, output={output!r}")

    seconds = int(match.group(1))
    fraction = match.group(2) or "0"
    fraction = fraction[:9].ljust(9, "0")

    return seconds + int(fraction) / 1_000_000_000


@pytest.fixture(scope="function")
def dynamic_case_time_context(
    request: pytest.FixtureRequest,
    dynamic_capture_service: DynamicModelCaptureService | None,
) -> CaseTimeContext | None:
    """动态模型用例的设备时间上下文。

    每个用例开始时只对 main 设备采样一次 PC/设备时间 offset，并挂到
    pytest item 上。通用 session 用例结果写入逻辑会自动使用该上下文转换
    started_at / stopped_at / steps.timestamp。
    """

    if dynamic_capture_service is None:
        return None
    adb = dynamic_capture_service.adb

    try:
        context = capture_android_device_time_context(adb)
    except Exception:
        logging.getLogger("exfw.dynamic_model.time_sync").exception(
            "动态模型设备时间同步失败，当前用例继续使用 PC 时间：serial=%s",
            adb.serial,
        )
        return None

    set_case_time_context(request.node, context)
    return context
