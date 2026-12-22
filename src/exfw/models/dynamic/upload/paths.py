"""任务登记时可替换报告端的输出根目录，本地仍按 output_dir 写入。"""
from pathlib import Path, PureWindowsPath

from exfw.project_config import resolve_output_root


def report_directory(task_dir: Path, project: dict, project_root: Path) -> str:
    task_dir = task_dir.resolve()
    execution = project.get("execution", {})
    if "path_mapping" in execution:
        raise ValueError("请将 execution.path_mapping 改为 execution.remote_output_dir，直接填写 output_dir 对应的共享目录")
    remote = execution.get("remote_output_dir")
    if remote is None:
        return str(task_dir)
    if not isinstance(remote, str) or not remote.strip():
        raise ValueError("execution.remote_output_dir 必须为非空路径")
    # 共享路径由报告端访问，测试机只拼接路径，不探测网络共享。
    remote_root = PureWindowsPath(remote.strip())
    if not remote_root.is_absolute() or ".." in remote_root.parts:
        raise ValueError("execution.remote_output_dir 必须是绝对路径")
    # 正式任务保留任务名，调试任务保留 debug_runs/<uuid>。
    suffix = task_dir.relative_to(resolve_output_root(project_root, project))
    return str(remote_root / suffix)
