"""从当前设备状态开始一次实时模型操作。"""

import time

from .device_tools import DeviceTools
from .runtime import AgentError, AgentLoop, AgentResult, Tool, ToolResult
from .runtime.model import ChatModel
from .settings import AgentSettings, ModelConfig


class LiveSession:
    def __init__(self, settings: AgentSettings, model: str | None):
        self.config = ModelConfig.load(model, settings=settings)
        self.summary_interval = settings.summary_interval
        self.initial: ToolResult | None = None

    def run(
        self, goal: str, tools: DeviceTools, *, prompt: str, summary_prompt: str,
        context: dict | None, deadline: float, max_turns: int,
        exclude_tools: tuple[str, ...] = (), finish_tool: Tool | None = None,
        final_summary_timeout: float | None = None,
        observation_labels: dict[str, str] | None = None,
    ) -> AgentResult:
        tools.vision = self.config.supports_vision
        self.initial = tools.observe()
        definitions = [tool for tool in tools.definitions() if tool.name not in exclude_tools]
        if final_summary_timeout is None and deadline <= time.monotonic():
            raise AgentError("开始模型操作前已超时")
        with ChatModel(self.config) as client:
            return AgentLoop(client, prompt, definitions).run(
                goal, self.initial, context=context, finish_tool=finish_tool,
                summary_interval=self.summary_interval, summary_prompt=summary_prompt,
                max_turns=max_turns, deadline=deadline, final_summary_timeout=final_summary_timeout,
                observation_labels=observation_labels,
            )
