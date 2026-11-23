"""审核一个巡检任务，或直接抽查指定截图。"""

import json
from argparse import ArgumentParser
from collections.abc import Callable
from pathlib import Path

from exfw.common.json_file import atomic_write_json
from exfw.models.ui_adaptation.controls import control_snapshot
from exfw.models.ui_adaptation.review.dedup import GoalReview
from exfw.models.ui_adaptation.review.reviewer import ImageReviewer, review_images

# 填一个任务目录，或填一张或多张图片路径。
REVIEW_PATHS: list[str | Path] = [
    # r"outputs\lab_a",
    # r"outputs\lab_a\round_001\case_id\screens\goal_001\obs_1.jpg",
]
OVERWRITE = False  # 重新审核已经生成报告的用例。


def review_task(
    task_dir: str | Path,
    *,
    overwrite: bool = False,
    on_progress: Callable[[str], None] | None = None,
) -> list[Path]:
    """审核目录下的巡检用例，返回本次生成的报告路径。"""
    root = Path(task_dir).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"任务目录不存在或无法读取：{root}")
    indexes = sorted(root.rglob("exploration.json"))
    if not indexes:
        raise ValueError(f"任务目录中找不到 exploration.json：{root}")
    if not overwrite:
        indexes = [path for path in indexes if not path.with_name("visual_review.json").exists()]

    reports = []
    reviewer = None
    for case_number, index_path in enumerate(indexes, 1):
        output = index_path.with_name("visual_review.json")
        goals = _read_screenshots(index_path)
        screenshot_count = sum(len(observations) for observations in goals)
        if on_progress is not None:
            case = index_path.parent.relative_to(root.parent).as_posix()
            on_progress(f"[用例 {case_number}/{len(indexes)}] {case}，共 {screenshot_count} 张截图")
        if reviewer is None:
            reviewer = ImageReviewer()
        images = []
        for observations in goals:
            goal = GoalReview(index_path.parent, reviewer)
            for observation in observations:
                if on_progress is not None:
                    on_progress(f"  [截图 {len(images) + 1}/{screenshot_count}] {observation['screenshot']}")
                images.append(_review_screenshot(goal, observation))
        atomic_write_json(output, {"model": reviewer.model_name, "images": images})
        reports.append(output)
        if on_progress is not None:
            duplicates = sum("duplicate_of" in row for row in images)
            on_progress(f"  已处理 {len(images)} 张，跳过重复截图 {duplicates} 张")
    return reports


def _review_screenshot(goal: GoalReview, observation: dict) -> dict:
    screenshot = observation["screenshot"]
    path = (goal.case_dir / screenshot).resolve()
    if not path.is_relative_to(goal.case_dir / "screens"):
        return {"image": screenshot, "error": "截图路径不在用例的 screens 目录内"}
    image = path.relative_to(goal.case_dir).as_posix()
    if not path.is_file():
        return {"image": image, "error": "截图文件不存在"}

    return goal.review(path, control_snapshot(observation))


def _read_screenshots(index_path: Path) -> list[list[dict]]:
    try:
        index = json.loads(index_path.read_text(encoding="utf-8-sig"))
        goals = []
        for goal in index["goals"]:
            observations = []
            for observation in goal["observations"]:
                if "screenshot" not in observation:
                    continue
                path = observation["screenshot"]
                if not isinstance(path, str) or not path:
                    raise ValueError("screenshot 必须是非空路径")
                observations.append(observation)
            goals.append(observations)
        return goals
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"无法读取巡检截图索引 {index_path}：{exc}") from exc


def main() -> int:
    parser = ArgumentParser(description="审核巡检任务或在 REVIEW_PATHS 指定的截图")
    parser.add_argument("task_dir", nargs="?", help="巡检任务目录，省略时读取 REVIEW_PATHS")
    parser.add_argument("--overwrite", action="store_true", help="重新审核已有报告的用例")
    args = parser.parse_args()

    selected = REVIEW_PATHS if args.task_dir is None else [args.task_dir]
    if not selected:
        parser.error("请在 task.py 顶部填写 REVIEW_PATHS，或传入任务目录。")
    paths = [Path(path).expanduser() for path in selected]
    is_task = args.task_dir is not None or (len(paths) == 1 and paths[0].is_dir())
    try:
        if not is_task:
            if any(path.is_dir() for path in paths):
                raise ValueError("REVIEW_PATHS 请填写一个任务目录，或一组图片路径。")
            print(json.dumps(review_images(paths), ensure_ascii=False, indent=2))
            return 0
        reports = review_task(
            paths[0], overwrite=OVERWRITE or args.overwrite, on_progress=lambda message: print(message, flush=True),
        )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    for report in reports:
        print(report)
    if not reports:
        print("这些用例已有审核报告。设置 OVERWRITE = True 或传入 --overwrite 可以重新审核。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
