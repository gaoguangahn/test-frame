"""项目 YAML 的加载与路径处理，不依赖 pytest 或具体模型。"""
import re
from pathlib import Path, PureWindowsPath
from typing import Any
import yaml


def find_project_config(start: Path) -> Path:
    start = Path(start).resolve()
    for directory in (start, *start.parents):
        candidate = directory / "project.yaml"
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"未找到 project.yaml（从 {start} 向上查找）；请使用 --project-config 指定。")


def resolve_project_path(project_root: Path, raw_path: str) -> Path:
    value = raw_path.strip()
    if not value:
        raise ValueError("路径不能为空。")
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (project_root / path).resolve()


def load_project_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"配置文件不存在：{path}")
    with path.open("r", encoding="utf-8") as stream:
        data = yaml.safe_load(stream) or {}
    if not isinstance(data, dict):
        raise TypeError("YAML 根节点必须是映射对象。")
    if data.get("testbeds") is not None and not isinstance(data["testbeds"], dict):
        raise TypeError("配置中的 testbeds 必须是映射对象。")
    return data


def resolve_task_dir(root: Path, config: dict) -> Path:
    """任务名只占一级目录，型号、版本和时间不参与路径计算。"""
    execution = config.get("execution")
    if not isinstance(execution, dict):
        raise ValueError("请在 execution 下配置 name 和 output_dir。")
    name = execution.get("name")
    if (not isinstance(name, str) or not name.strip() or name != name.strip()
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name.endswith(".")
            or PureWindowsPath(name).is_reserved()):
        raise ValueError("execution.name 必须是非空且合法的单级任务目录名。")
    return resolve_output_root(root, config) / name


def resolve_output_root(root: Path, config: dict) -> Path:
    """本地输出根目录，相对路径以项目配置文件所在目录为基准。"""
    parent = config.get("execution", {}).get("output_dir", "outputs")
    if not isinstance(parent, str) or not parent.strip():
        raise ValueError("execution.output_dir 必须为非空路径。")
    return resolve_project_path(root, parent)


def execution_rounds(config: dict) -> int | None:
    """省略轮次时执行 pytest 原生流程，显式设为 1 也会执行轮次采集。"""
    execution = config.get("execution", {})
    if not isinstance(execution, dict):
        raise ValueError("execution 必须为映射。")
    rounds = execution.get("rounds")
    if rounds is not None and (type(rounds) is not int or rounds < 1):
        raise ValueError("execution.rounds 必须是正整数。")
    return rounds
