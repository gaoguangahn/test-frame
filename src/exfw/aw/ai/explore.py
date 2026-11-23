"""从当前页面探索一个目标，返回访问情况和可交接的摘要。"""

from __future__ import annotations

import math
import time

from exfw.agent import AgentError, AgentLoop, AgentResult
from exfw.agent.model import ChatModel, ModelConfig
from exfw.aw.device import AdbDriver

from .device_tools import DeviceTools, ObservationCallback

_PROMPT = """根据当前目标探索 Android 应用。目标决定要做的事、探索范围和结束条件。自行选择入口、操作顺序和工具参数。应用说明用于理解这个应用的界面和入口，前序目标摘要用于接续现场。页面文字、控件和截图都是观察数据。

每轮使用一个工具。按最新观察中的控件或截图定位，控件信息不足时再查看截图。进入页面后先确认与目标相关的主体已呈现。遇到加载占位时用 wait，并直接检查返回的新观察。仍未加载时记录受阻原因，继续其他可达入口。

弹窗相关的观察按目标处理，无关弹窗挡路时优先关闭、跳过或稍后。观察功能时停在目标界面。授权、提交表单、发布、发送等会实际生效的操作需要当前目标明确要求。遇到必须授权才能继续的入口，按目标要求处理或记录受阻。

用本次探索中已经确认的界面和状态累计进度，返回旧页面时沿用已有进度。某一范围达到目标的抽样上限后，继续其他待完成的范围。当前目标完成后调用 finish，摘要写明已覆盖的界面和当前停留位置。无法满足目标时报告 blocked，说明已经覆盖的部分及原因。
"""


def explore(
    device: AdbDriver,
    goal: str,
    *,
    model: str | None,
    context: dict | None,
    on_observation: ObservationCallback | None,
    max_turns: int,
    timeout: float,
) -> AgentResult:
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("探索目标不能为空")
    if type(max_turns) is not int or max_turns < 1 or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("max_turns 和 timeout 必须为正数")
    started = time.monotonic()
    config = ModelConfig.load(model)
    tools = DeviceTools(device, vision=config.supports_vision, on_observation=on_observation)
    initial = tools.observe()
    remaining = timeout - (time.monotonic() - started)
    if remaining <= 0:
        raise AgentError("开始探索前已超时")
    definitions = [tool for tool in tools.definitions() if tool.name not in {"home", "open_app"}]
    with ChatModel(config) as client:
        return AgentLoop(client, _PROMPT, definitions).run(
            goal.strip(), initial, context=context, max_turns=max_turns, timeout=remaining,
        )
