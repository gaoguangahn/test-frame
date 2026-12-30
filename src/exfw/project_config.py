"""项目 YAML 的加载与路径处理，不依赖 pytest 或具体模型。"""
import re
from pathlib import Path, PureWindowsPath
from typing import Annotated

import yaml
from pydantic import AfterValidator, BaseModel, ConfigDict, PositiveInt, ValidationError, field_validator


class ConfigModel(BaseModel, frozen=True):
    model_config = ConfigDict(strict=True, extra="forbid")


def directory_name(value: str) -> str:
    """任务名与测试床名都只占一个目录层级。"""
    if (not value or value != value.strip() or value.endswith(".")
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', value) or PureWindowsPath(value).is_reserved()):
        raise ValueError("必须是非空且合法的单级目录名")
    return value


def non_blank(value: str) -> str:
    if not value.strip() or value != value.strip():
        raise ValueError("不能为空或包含首尾空格")
    return value


DirectoryName = Annotated[str, AfterValidator(directory_name)]
NonBlank = Annotated[str, AfterValidator(non_blank)]


class ExecutionConfig(ConfigModel, frozen=True):
    name: DirectoryName | None = None
    output_dir: NonBlank = "outputs"
    rounds: PositiveInt | None = None

    @field_validator("name", "rounds", mode="before")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("请填写有效值或省略该字段")
        return value


class ModelSettings(ConfigModel, extra="allow", frozen=True):
    """只有正在执行的模型才解析自己的配置块。"""


class ProjectConfig(ConfigModel, frozen=True):
    """执行和预置共享的字段。测试床由各入口声明所需的设备信息。"""

    execution: ExecutionConfig = ExecutionConfig()
    test_models: ModelSettings = ModelSettings()


class _ProjectLoader(yaml.SafeLoader):
    def compose_mapping_node(self, anchor):
        # 在 PyYAML 展开 << 合并前检查显式键，允许模板中的默认值被覆盖。
        node = super().compose_mapping_node(anchor)
        seen = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode) or key.tag == "tag:yaml.org,2002:merge":
                continue
            name = key.value if key.tag == "tag:yaml.org,2002:value" else self.construct_object(key)
            if name in seen:
                raise ValueError(f"第 {key.start_mark.line + 1} 行 YAML 键重复：{key.value!r}")
            seen.add(name)
        return node


def find_project_config(start: Path) -> Path:
    start = Path(start).resolve()
    for directory in (start, *start.parents):
        candidate = directory / "project.yaml"
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"未找到 project.yaml（从 {start} 向上查找）；请使用 --project-config 指定。")


def resolve_project_path(project_root: Path, raw_path: str) -> Path:
    path = Path(raw_path).expanduser()
    return path.resolve() if path.is_absolute() else (project_root / path).resolve()


def load_project_config[T: ConfigModel](path: Path, schema: type[T]) -> T:
    """按入口指定的模型一次校验 YAML，错误路径与配置文件字段一致。"""
    if not path.is_file():
        raise FileNotFoundError(f"配置文件不存在：{path}")
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=_ProjectLoader)
    except (yaml.YAMLError, ValueError) as error:
        raise ValueError(f"{path} YAML 配置无效：{error}") from error
    try:
        return schema.model_validate(
            {} if data is None else data, context={"root": path.resolve().parent},
        )
    except ValidationError as error:
        issues = []
        for issue in error.errors(include_url=False, include_input=False):
            key = ".".join(map(str, issue["loc"])) or path.name
            message = issue["msg"].removeprefix("Value error, ")
            if issue["type"] == "extra_forbidden":
                message = "未知配置项"
            issues.append(f"  {key}  {message}")
        raise ValueError(f"{path} 配置校验失败，共 {len(issues)} 项\n" + "\n".join(issues)) from None
