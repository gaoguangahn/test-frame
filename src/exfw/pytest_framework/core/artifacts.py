from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from exfw.project_config import directory_name

from .path import safe_path_name


@dataclass(frozen=True)
class CaseArtifacts:
    """当前用例的通用产物路径。"""

    root_dir: Path
    run_dir: Path
    case_dir: Path
    round_no: int | None
    case_id: str
    repeat_no: int | None = None
    directories: dict[str, Path] = field(default_factory=dict, compare=False, repr=False)


def build_session_output_dir(output_root: Path, testbed_name: str | None) -> Path:
    """通用 pytest 和 runner 使用相同的测试床会话目录。"""
    if testbed_name is None:
        return output_root
    return output_root / directory_name(testbed_name)


def build_run_artifact_dir(*, output_dir: Path, round_no: int | None) -> Path:
    """未启用轮次目录时直接使用本次会话目录。"""
    if round_no is None:
        return output_dir
    return output_dir / f"round_{round_no:03d}"


def build_case_artifacts(
    *,
    output_dir: Path,
    round_no: int | None,
    nodeid: str,
    repeat_no: int | None = None,
) -> CaseArtifacts:
    """返回统一用例产物路径；不提前创建目录。"""
    run_dir = build_run_artifact_dir(output_dir=output_dir, round_no=round_no)
    case_id = build_case_id(nodeid)
    case_dir = run_dir / case_id
    if repeat_no is not None:
        case_dir /= f"repeat_{repeat_no:03d}"

    return CaseArtifacts(
        root_dir=output_dir,
        run_dir=run_dir,
        case_dir=case_dir,
        round_no=round_no,
        case_id=case_id,
        repeat_no=repeat_no,
    )


def build_case_id(nodeid: str) -> str:
    """根据 pytest nodeid 生成简洁且稳定的用例产物标识。

    目录名优先使用 pytest 方法名，方便和报告中的 case 名称对应；同时追加
    nodeid 的短哈希，避免不同类/文件中同名方法或参数化用例发生目录冲突。
    """
    parts = nodeid.split("::")
    method_name = parts[-1]
    digest = hashlib.sha1(nodeid.encode("utf-8")).hexdigest()[:8]
    case_name = f"{method_name}__{digest}"

    return safe_path_name(case_name, max_length=80)
