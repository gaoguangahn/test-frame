"""在同一台设备上串联多个探索目标，传递简短的现场交接。"""

from contextlib import closing, nullcontext
from dataclasses import asdict
from functools import partial
from pathlib import Path

from exfw.agent import AgentResult
from exfw.aw.ai import DeviceAgent

from .artifacts import InspectionArtifacts
from .review.session import ReviewSession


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
    review: bool = False,
) -> list[AgentResult]:
    if not isinstance(package, str) or not package.strip():
        raise ValueError("巡检应用包名不能为空")
    if not goals or isinstance(goals, str) or any(not isinstance(goal, str) or not goal.strip() for goal in goals):
        raise ValueError("请用 inspection_goals 定义至少一个非空的巡检目标")

    package = package.strip()
    artifacts = InspectionArtifacts(case_dir, package, agent.device.serial, notes, goals)
    results: list[AgentResult] = []
    previous: list[dict] = []
    with closing(ReviewSession(case_dir)) if review else nullcontext() as session:
        if session:
            artifacts.data["visual_review"] = session.output.name
        artifacts.save()
        agent.device.start_pkg(package)
        for index, goal in enumerate(goals):
            context = {"应用包名": package, "应用说明": notes}
            if previous:
                context["前序目标"] = [
                    entry | {"摘要": entry["摘要"][:120]} for entry in previous[:-1]
                ] + previous[-1:]

            entry = artifacts.goals[index]
            entry["status"] = "running"
            try:
                result = agent.explore(
                    goal, model=model, context=context, max_turns=max_turns, timeout=timeout,
                    on_observation=partial(
                        artifacts.record_observation, index,
                        on_saved=partial(session.add, index) if session else None,
                    ),
                )
                entry.update(asdict(result))
            except Exception as exc:
                entry.update(status="error", summary=str(exc))
                raise
            finally:
                artifacts.save()
            results.append(result)
            previous.append({"目标": goal, "状态": result.status, "摘要": result.summary})
    return results
