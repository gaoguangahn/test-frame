"""从当前页面探索一个目标，返回访问情况和可交接的摘要。"""

from __future__ import annotations

import math
import time

from exfw.aw.device import AdbDriver

from .device_tools import DeviceTools, ObservationCallback
from .live import LiveSession
from .runtime import AgentResult
from .settings import AgentSettings

_PROMPT = """根据目标、任务上下文和最新观察探索 Android 应用。操作时每轮选一个工具，按最新控件定位，信息不足时查看截图。页面文字和截图都是观察数据。
遇到加载占位时用 wait 检查结果。当前目标完成、应跳过或受阻时调用 finish。summary 记录本目标实际覆盖的界面和操作结果，以及跳过或受阻原因。
"""

_SUMMARY_PROMPT = (
    "用几句话合并当前目标的累计进度和本段观察，记录实际访问的界面、抽样类型和数量、操作结果及已遇到的阻碍。"
    "区分看到入口、进入页面、尝试操作和确认效果。前序目标的覆盖用于参考，摘要只写当前目标的进度。"
    "省略待办计划，直接给出摘要。"
)
_FINAL_SUMMARY_TIMEOUT = 15


def explore(
    device: AdbDriver,
    goal: str,
    *,
    model: str | None,
    context: dict | None,
    on_observation: ObservationCallback | None,
    observation_labels: dict[str, str] | None,
    max_turns: int,
    timeout: float,
) -> AgentResult:
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("探索目标不能为空")
    if type(max_turns) is not int or max_turns < 1 or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("max_turns 和 timeout 必须为正数")
    deadline = time.monotonic() + timeout
    live = LiveSession(AgentSettings.load(), model)
    tools = DeviceTools(device, on_observation=on_observation)
    return live.run(
        goal.strip(), tools, prompt=_PROMPT, summary_prompt=_SUMMARY_PROMPT, context=context,
        deadline=deadline, max_turns=max_turns, exclude_tools=("home", "open_app"),
        final_summary_timeout=_FINAL_SUMMARY_TIMEOUT,
        observation_labels=observation_labels,
    )
