"""设备 AI 入口，按目标选择单条操作或界面探索。"""

from __future__ import annotations

import logging

from exfw.aw.device import AdbDriver

from .act.execute import ActExecutor, ActResult
from .act.store import CaseActStore
from .device_tools import ObservationCallback
from .explore import explore
from .runtime import AgentResult


class DeviceAgent:
    def __init__(self, device: AdbDriver, *, store: CaseActStore | None = None,
                 logger: logging.Logger | None = None):
        self.device = device
        self._act = ActExecutor(device, store=store, logger=logger or logging.getLogger(__name__))

    def act(
        self,
        instruction: str,
        *,
        model: str | None = None,
        max_turns: int = 25,
        timeout: float = 90,
    ) -> ActResult:
        """完成一条明确指令，启用缓存时优先回放。"""
        return self._act.run(instruction, model=model, max_turns=max_turns, timeout=timeout)

    def explore(
        self,
        goal: str,
        *,
        model: str | None = None,
        context: dict | None = None,
        on_observation: ObservationCallback | None = None,
        observation_labels: dict[str, str] | None = None,
        max_turns: int = 25,
        timeout: float = 90,
    ) -> AgentResult:
        """探索一个目标。提供观察回调时，每次观察都附带归档用的 JPEG 截图。"""
        return explore(
            self.device, goal, model=model, context=context, on_observation=on_observation,
            max_turns=max_turns, timeout=timeout, observation_labels=observation_labels,
        )
