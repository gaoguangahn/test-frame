"""按配置执行轮级和用例级采集。每个采集项只交付本次实际取得的文件。"""
import logging
from dataclasses import dataclass, field
from pathlib import Path

from exfw.aw.device import AdbCommands
from exfw.aw.trace import TraceCollector

from ..result.models import empty_capture
from .logs.continuous import LOGCAT_NAMES, ContinuousLog
from .logs.radar import collect_radar, reset_radar
from .logs.snapshot import collect_snapshot, reset_io_measure
from .profile import CaptureProfile
from .trace import DynamicTraceCollector, finish_traces, prepare_traces

logger = logging.getLogger(__name__)


@dataclass
class _Round:
    directory: Path
    running: list[ContinuousLog] = field(default_factory=list)
    capture: dict = field(default_factory=empty_capture)


@dataclass
class _Case:
    offset: int
    capture: dict = field(default_factory=empty_capture)
    radar_start: float | None = None
    io_measure_ready: bool = False


def _log(capture, name, stage, path=None, error=None):
    if path is not None:
        capture["logs"].append({"name": name, "stage": stage, "path": path})
    if error:
        logger.warning("日志采集异常：%s %s，%s", name, stage, error)
        capture["errors"].append({"name": name, "stage": stage, "error": str(error)})


def _snapshot(capture, adb, name, directory, stage):
    try:
        path, errors = collect_snapshot(adb, name, directory, stage)
        _log(capture, name, stage, path, "；".join(errors))
    except Exception as exc:
        _log(capture, name, stage, error=exc)


def _relative_log_paths(capture, root_dir):
    for item in capture["logs"]:
        item["path"] = item["path"].relative_to(root_dir).as_posix()


class DynamicModelCaptureService:
    """每个实例绑定一台设备，当前轮次和用例的状态互相独立。"""

    def __init__(self, *, adb: AdbCommands, profile: CaptureProfile):
        self._adb = adb
        self.profile = profile
        self._trace_collector = TraceCollector(serial=adb.serial)
        self._round: _Round | None = None
        self._case: _Case | None = None

    @property
    def adb(self) -> AdbCommands:
        return self._adb

    def start_round_capture(self, *, logs_dir: Path) -> None:
        if self._round is not None:
            raise RuntimeError(f"设备 {self.adb.serial} 的轮次采集已启动")
        logs_dir.mkdir(parents=True, exist_ok=True)
        state = self._round = _Round(logs_dir)
        names = self.profile.round_start
        # 所有 Logcat 进程共用缓冲区，清理失败时整组跳过，内核日志独立。
        logcat_error = None
        if not LOGCAT_NAMES.isdisjoint(names):
            try:
                self.adb.shell_checked("logcat -b all -c")
            except Exception as exc:
                logcat_error = exc
        for name in names:
            if logcat_error is not None and name in LOGCAT_NAMES:
                _log(state.capture, name, "start", error=logcat_error)
                continue
            try:
                state.running.append(ContinuousLog(self.adb, name, logs_dir))
            except Exception as exc:
                _log(state.capture, name, "start", error=exc)

    def stop_round_capture(self, *, root_dir: Path) -> dict:
        state, self._round = self._round, None
        if state is None:
            raise RuntimeError(f"设备 {self.adb.serial} 未启动轮次采集")
        try:
            for name in self.profile.round_end:
                _snapshot(state.capture, self.adb, name, state.directory, "collect")
        finally:
            for process in reversed(state.running):
                try:
                    _log(state.capture, process.name, "stop", process.stop())
                except Exception as exc:
                    _log(state.capture, process.name, "stop", error=exc)
        _relative_log_paths(state.capture, root_dir)
        return state.capture

    def create_tracer(self, *, case_name: str, round_no: int) -> DynamicTraceCollector:
        return DynamicTraceCollector(collector=self._trace_collector, case_name=case_name, round_no=round_no)

    def prepare_case(self, *, logs_dir: Path) -> None:
        if self._case is not None:
            raise RuntimeError(f"设备 {self.adb.serial} 的用例采集已启动")
        logs_dir.mkdir(parents=True, exist_ok=True)
        offset, cleaned = prepare_traces(self._trace_collector, self.adb.serial)
        state = self._case = _Case(offset)
        if not cleaned:
            state.capture["errors"].append({"name": "trace", "stage": "clean", "error": "设备 Trace 目录未清理"})
        for name in self.profile.case_start:
            if name == "radar":
                try:
                    state.radar_start = reset_radar(self.adb)
                except Exception as exc:
                    _log(state.capture, name, "start", error=exc)
            else:
                _snapshot(state.capture, self.adb, name, logs_dir, "start")

        # 在前置快照完成后清零。没有可靠起点时，不交付这一例的累计 IO。
        if "io_measure" in self.profile.case_end:
            try:
                reset_io_measure(self.adb)
                state.io_measure_ready = True
            except Exception as exc:
                _log(state.capture, "io_measure", "start", error=exc)

    def finish_case(self, *, logs_dir, traces_dir, root_dir, time_context):
        state, self._case = self._case, None
        if state is None:
            raise RuntimeError(f"设备 {self.adb.serial} 未启动用例采集")
        for name in self.profile.case_end:
            if name == "io_measure" and not state.io_measure_ready:
                continue
            if name == "radar":
                if state.radar_start is None:
                    continue
                try:
                    path = collect_radar(self.adb, logs_dir, state.radar_start)
                    _log(state.capture, name, "end", path)
                except Exception as exc:
                    _log(state.capture, name, "end", error=exc)
            else:
                _snapshot(state.capture, self.adb, name, logs_dir, "end")

        snapshot = finish_traces(
            self._trace_collector, self.adb.serial, state.offset, traces_dir, root_dir, time_context,
            capture=state.capture,
        )
        _relative_log_paths(state.capture, root_dir)
        return state.capture, snapshot

    def acknowledge_traces(self, snapshot):
        self._trace_collector.acknowledge_trace_records(self.adb.serial, snapshot)
