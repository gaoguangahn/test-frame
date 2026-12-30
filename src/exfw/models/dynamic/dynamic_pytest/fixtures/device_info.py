"""准备动态模型设备，采集本次主设备信息并异步注册。"""
from __future__ import annotations

import json
import logging
from typing import Any

import pytest

from exfw.aw.device import AdbDriver
from exfw.pytest_framework.core.runtime import RunConfig
from ..runtime import get_dynamic_model_runtime


@pytest.fixture(scope="session")
def dynamic_main_device(devices, pytestconfig: pytest.Config) -> AdbDriver:
    """取得动态模型共用的原始 main 驱动，保留连接失败诊断。"""
    try:
        return devices[get_dynamic_model_runtime(pytestconfig).main_spec.name]
    except KeyError:
        pytest.fail(
            "动态模型用例需要名为 main 的主设备，但当前未找到。",
            pytrace=False,
        )


@pytest.fixture(scope="session")
def dynamic_main_device_info(
    run_config: RunConfig,
    devices,
    dynamic_main_device: AdbDriver,
    pytestconfig,
) -> dict[str, Any]:
    """尝试唤醒测试床设备，保存 main 设备信息到本次任务目录。"""

    main_device = dynamic_main_device

    # 动态模型跑测前尝试唤醒设备，连接驱动本身保留当前亮灭屏状态。
    logger = logging.getLogger("exfw.fixture.dynamic_device_preparation")
    for name in devices:
        try:
            device = devices[name]
            device.shell_cmd("input keyevent 224")
            device.shell_cmd("wm dismiss-keyguard")
        except Exception:
            logger.warning("动态模型唤醒/解锁失败: %s", name, exc_info=True)

    runtime = get_dynamic_model_runtime(pytestconfig)
    main_spec = runtime.main_spec
    detail_info = main_device.get_detail_info()
    device_info: dict[str, Any] = {
        "name": main_spec.name,
        "serial": main_spec.serial,
        "model": main_spec.model or getattr(main_device, "model", None) or detail_info.get("model", ""),
        "driver": main_spec.driver,
        "detail": detail_info,
    }

    run_config.output_dir.mkdir(parents=True, exist_ok=True)
    device_info_file = run_config.output_dir / "main_device_info.json"
    device_info_file.write_text(
        json.dumps(device_info, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

    runtime.case_result_reporter.start_upload(runtime.task_id)
    return device_info
