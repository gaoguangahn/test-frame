"""为使用 Android Agent 的测试模型提供会话隔离与产物路径。"""

from __future__ import annotations

import logging
from collections.abc import Callable
from hashlib import sha256
from uuid import uuid4
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from exfw.aw.ai import DeviceAgent
from exfw.aw.device import AdbDriver
from exfw.pytest_framework.core.artifacts import CaseArtifacts
from exfw.pytest_framework.core.path import safe_path_name
from exfw.pytest_framework.core.runtime import DeviceSpec


@pytest.fixture(scope="session")
def _ai_session_id() -> str:
    return uuid4().hex


@pytest.fixture
def device_agent_factory(
    request: pytest.FixtureRequest,
    case_artifacts: CaseArtifacts,
    test_logger: logging.Logger,
    device_specs: tuple[DeviceSpec, ...],
    _ai_session_id: str,
) -> Callable[[AdbDriver], DeviceAgent]:
    """仅在调用方请求 AI 工厂时加载旧 AI 实现。"""
    from exfw.aw.ai import DeviceAgent
    from exfw.aw.ai.act.store import CaseActStore
    nodeid = request.node.nodeid
    session_serial = device_specs[0].serial if len(device_specs) == 1 else None
    agents: dict[str, DeviceAgent] = {}

    def create(device: AdbDriver) -> DeviceAgent:
        serial = device.serial
        if serial not in agents:
            file_name = case_artifacts.case_id
            if case_artifacts.repeat_no is not None:
                file_name += f"__repeat_{case_artifacts.repeat_no:03d}"
            if serial != session_serial:
                digest = sha256(serial.encode("utf-8")).hexdigest()[:8]
                file_name += f"__{safe_path_name(serial, max_length=48)}_{digest}"
            path = case_artifacts.root_dir / "ai" / f"{file_name}.json"
            store = CaseActStore(path, nodeid, case_artifacts.round_no or 1, session_id=_ai_session_id)
            agents[serial] = DeviceAgent(device, store=store, logger=test_logger)
        return agents[serial]

    return create
