"""在同一台设备上按顺序执行一组巡检目标。"""

import math
from collections.abc import Sequence
from dataclasses import asdict
from functools import partial
from pathlib import Path

from exfw.aw.ai import AgentResult, DeviceAgent

from ..artifacts.store import InspectionArtifacts

_SCREENSHOT_LABELS = {
    "valid": "首次看到的有效页面，或新出现且值得审核的状态，例如详情、键盘、面板或全屏。可见布局缺陷也属于有效证据。",
    "invalid": "重复页面、失败重试且页面未变、加载或转场中的临时画面。",
    "unsure": "观察证据不足，交由归档规则筛选。",
}


def run_inspection(
    agent: DeviceAgent,
    package: str,
    goals: Sequence[str],
    case_dir: Path,
    *,
    model: str | None,
    max_turns: int,
    timeout: float,
) -> list[AgentResult]:
    if not isinstance(package, str) or not package.strip():
        raise ValueError("巡检应用包名不能为空")
    if not isinstance(goals, Sequence) or isinstance(goals, str) or not goals or any(
        not isinstance(goal, str) or not goal.strip() for goal in goals
    ):
        raise ValueError("请通过 goals 或 inspection_goals 指定至少一个非空目标")
    if type(max_turns) is not int or max_turns < 1 or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("max_turns 和 timeout 必须为正数")

    package = package.strip()
    goals = tuple(goal.strip() for goal in goals)
    coverage: list[str] = []
    results: list[AgentResult] = []

    artifacts = InspectionArtifacts(case_dir, package, agent.device.serial, goals)
    artifacts.save()
    try:
        agent.device.start_pkg(package)
        for index, goal in enumerate(goals):
            entry = artifacts.goals[index]
            entry["status"] = "running"
            context = {
                "应用包名": package,
                "截图标记": "调用工具和 finish 时，用 observation_label 标记最新观察的审核价值。",
            }
            if coverage:
                context["此前覆盖记录（供当前目标复用）"] = coverage.copy()
            try:
                result = agent.explore(
                    goal, model=model, context=context, max_turns=max_turns, timeout=timeout,
                    on_observation=partial(artifacts.record_observation, index),
                    observation_labels=_SCREENSHOT_LABELS,
                )
            except Exception as exc:
                entry.update(status="error", summary=str(exc))
                raise
            entry.update(asdict(result))
            results.append(result)
            if result.summary:
                coverage.append(result.summary)
            artifacts.save()
        artifacts.data["status"] = "blocked" if any(result.status == "blocked" for result in results) else "completed"
    except Exception as exc:
        artifacts.data.update(status="error", summary=str(exc))
        raise
    finally:
        artifacts.archive()
        artifacts.save()
    return results
