"""仅在任务登记时把本地任务目录映射到共享目录，不改变本地写入路径。"""
from pathlib import Path, PureWindowsPath


def report_directory(task_dir: Path, project: dict) -> str:
    task_dir = Path(task_dir).resolve()
    mapping = project.get("execution", {}).get("path_mapping")
    if mapping is None:
        return str(task_dir)
    if not isinstance(mapping, dict) or not all(
        isinstance(mapping.get(k), str) and mapping[k].strip() for k in ("local", "remote")
    ):
        raise ValueError("execution.path_mapping 需要同时填写 local 和 remote")
    local = Path(mapping["local"])
    remote = PureWindowsPath(mapping["remote"])
    if not local.is_absolute() or not remote.is_absolute() or ".." in remote.parts:
        raise ValueError("execution.path_mapping 的 local 和 remote 必须是绝对路径")
    try:
        suffix = task_dir.relative_to(local.resolve())
    except ValueError as exc:
        raise ValueError(f"测试任务目录 {task_dir} 不在 execution.path_mapping.local {local} 下") from exc
    # 远程路径由读取端访问，登记时不探测共享目录，避免设备机需要共享读权限。
    return str(remote.joinpath(*suffix.parts))
