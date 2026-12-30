"""动态模型采集项按阶段和声明顺序执行。"""
from pathlib import Path
from typing import Literal, Self

from pydantic import field_validator, model_validator

from exfw.project_config import ConfigModel, load_project_config


class CaptureProfile(ConfigModel, frozen=True):
    round_start: list[Literal["jank_log", "events_log", "adb_log", "dmesg_log"]]
    round_end: list[Literal["dumpsys_meminfo"]]
    case_start: list[Literal["io_stat", "proc_memory", "radar"]]
    case_end: list[Literal["io_measure", "io_stat", "radar", "proc_memory"]]

    @field_validator("*")
    @classmethod
    def unique_names(cls, names: list[str]) -> list[str]:
        if len(names) != len(set(names)):
            raise ValueError("同一阶段不能重复配置采集项")
        return names

    @model_validator(mode="after")
    def check_radar(self) -> Self:
        if ("radar" in self.case_start) != ("radar" in self.case_end):
            raise ValueError("radar 需要同时配置用例开始重置和用例结束采集")
        return self


def load_capture_profile(path: Path | None = None) -> CaptureProfile:
    return load_project_config(path or Path(__file__).with_name("profile.yaml"), CaptureProfile)
