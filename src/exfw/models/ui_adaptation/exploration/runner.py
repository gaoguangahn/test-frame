"""在同一台设备上串联多个探索目标，传递简短的现场交接。"""

from dataclasses import asdict
from functools import partial
from pathlib import Path

from exfw.aw.ai import AgentResult, DeviceAgent

from ..artifacts.store import InspectionArtifacts


_EXECUTION_GUIDE = (
    "当前目标决定去哪些页面。前往目标的途中直接通过无关页面。进入目标范围内的页面后，"
    "按实际呈现的功能完成适用且尚未覆盖的代表性操作，再回到目标主线。默认规则由实际遇到的页面触发。\n"
    "用此前的覆盖事实复用已访问的页面和已确认的操作。仅看到入口、进入页面和确认操作效果分别计入覆盖。"
    "只有当前目标需要的缺项才继续补测。\n"
    "命中明确的跳过条件时立即调用 finish。正常遍历在目标范围已覆盖、当前页的抽样已收尾后调用 finish。\n"
    "同一事项发生冲突时，按 App 补充、当前目标、默认规则的顺序采用最具体的明确要求。\n"
    "每次调用工具时，用 observation_label 标记刚收到的观察，finish 时也标记最后一次观察。"
    "根据实际观察判断它能否代表一个值得审核的页面或交互状态。"
)

_SCREENSHOT_LABELS = {
    "valid": "首次看到的有效页面，或新出现且值得审核的状态，例如详情、键盘、面板或全屏。可见布局缺陷也属于有效证据。",
    "invalid": "重复页面、失败重试且页面未变、加载或转场中的临时画面。",
    "unsure": "观察证据不足，交由归档规则筛选。",
}


def run_inspection(
    agent: DeviceAgent,
    package: str,
    goals: tuple[str, ...],
    case_dir: Path,
    *,
    notes: str,
    model: str | None,
    max_turns: int,
    timeout: float,
) -> list[AgentResult]:
    if not isinstance(package, str) or not package.strip():
        raise ValueError("巡检应用包名不能为空")
    if not goals or isinstance(goals, str) or any(not isinstance(goal, str) or not goal.strip() for goal in goals):
        raise ValueError("请用 inspection_goals 定义至少一个非空的巡检目标")

    package = package.strip()
    rules = Path(__file__).with_name("rules.md").read_text(encoding="utf-8").strip()
    artifacts = InspectionArtifacts(case_dir, package, agent.device.serial, notes, goals)
    results: list[AgentResult] = []
    coverage: list[str] = []
    artifacts.save()
    try:
        agent.device.start_pkg(package)
        for index, goal in enumerate(goals):
            task = f"当前目标\n{goal}\n\n执行方式\n{_EXECUTION_GUIDE}\n\n默认巡检规则\n{rules}"
            if notes:
                task += f"\n\nApp 补充规则\n{notes}"
            context = {"应用包名": package}
            if coverage:
                context["此前覆盖记录（仅供复用）"] = coverage.copy()

            entry = artifacts.goals[index]
            entry["status"] = "running"
            try:
                result = agent.explore(
                    task, model=model, context=context, max_turns=max_turns, timeout=timeout,
                    on_observation=partial(artifacts.record_observation, index),
                    observation_labels=_SCREENSHOT_LABELS,
                )
                entry.update(asdict(result))
            except Exception as exc:
                entry.update(status="error", summary=str(exc))
                raise
            finally:
                artifacts.save()
            results.append(result)
            coverage.append(result.summary)
    finally:
        artifacts.archive()
        artifacts.save()
    return results
