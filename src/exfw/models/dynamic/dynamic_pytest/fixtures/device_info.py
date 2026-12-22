"""准备动态模型设备，采集本次主设备信息并异步注册。"""
from __future__ import annotations

import json
import logging
from typing import Any

import pytest

from exfw.aw.device import AdbDriver
from exfw.pytest_framework.core.runtime import DeviceSpec, RunConfig


@pytest.fixture(scope="session", autouse=True)
def dynamic_main_device_info(
    run_config: RunConfig,
    device_specs: tuple[DeviceSpec, ...],
    devices,
    pytestconfig,
) -> dict[str, Any]:
    """尝试唤醒测试床设备，保存 main 设备信息到本次任务目录。"""

    try:
        main_device: AdbDriver = devices["main"]
    except KeyError:
        pytest.fail(
            "动态模型用例需要名为 main 的主设备，但当前未找到。",
            pytrace=False,
        )

    # 动态模型跑测前尝试唤醒设备，连接驱动本身保留当前亮灭屏状态。
    logger = logging.getLogger("exfw.fixture.dynamic_device_preparation")
    for name in devices:
        try:
            device = devices[name]
            device.shell_cmd("input keyevent 224")
            device.shell_cmd("wm dismiss-keyguard")
        except Exception:
            logger.warning("动态模型唤醒/解锁失败: %s", name, exc_info=True)

    main_spec = None
    for spec in device_specs:
        if spec.name == "main":
            main_spec = spec
            break

    detail_info = main_device.get_detail_info()
    device_info: dict[str, Any] = {
        "name": "main",
        "serial": main_spec.serial
        if main_spec is not None
        else getattr(main_device, "serial", ""),
        "model": (
            main_spec.model
            if main_spec is not None and main_spec.model
            else getattr(main_device, "model", None) or detail_info.get("model", "")
        ),
        "driver": main_spec.driver if main_spec is not None else "adb",
        "detail": detail_info,
    }

    run_config.output_dir.mkdir(parents=True, exist_ok=True)
    device_info_file = run_config.output_dir / "main_device_info.json"
    device_info_file.write_text(
        json.dumps(device_info, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

    from ..runtime import get_dynamic_model_runtime
    runtime = get_dynamic_model_runtime(pytestconfig)
    if runtime.config.processing.upload_enabled and runtime.case_result_reporter:
        runtime.case_result_reporter.start_upload(runtime.task_id)
    return device_info
