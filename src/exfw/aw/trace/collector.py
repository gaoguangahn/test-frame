import logging
import shlex
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from logging import Logger
from pathlib import Path

import adbutils

from ..device import AdbCommands
from .utils import (
    PHONE_TRACE_DIR, IncompleteTraceError, setup_trace_environment, start_perfetto, stop_perfetto,
)


@dataclass(frozen=True)
class TraceRecord:
    """一份 Perfetto Trace 的采集记录及其描述。"""

    trace_path: str
    perfetto_pid: int | None
    serial: str
    description: str
    start_time: float
    end_time: float | None = None
    duration_seconds: float | None = None
    error: str | None = None
    discarded: bool = False


class TraceCollector:
    """
    Perfetto Trace 采集控制器。

    约束：
    1. 同一采集器实例中，同一设备同一时刻只允许一份活跃 Trace。
    2. 默认允许多设备并行。构造时指定 serial 可限制本实例只操作该设备。
    3. 本类只负责 Trace 的启动和停止，不关心测试步骤。
    同一设备若由多个采集器实例操作，调用方需避免并发采集。
    """

    __case_api__ = "tracer"

    def __init__(self, logger: Logger | None = None, *, serial: str | None = None):
        self.logger = logger or logging.getLogger("exfw.TraceCollector")
        self._bound_serial = serial

        # 保护活跃状态及待归档记录。
        self._state_lock = threading.Lock()

        # 保护 _device_locks 的创建过程。
        self._device_locks_lock = threading.Lock()

        # 同一设备上的 start / stop 必须串行。
        self._device_locks: dict[str, threading.Lock] = {}

        # 当前正在采集的 Trace：{serial: TraceRecord}
        self._active_traces: dict[str, TraceRecord] = {}

        # 每次尝试只归档一次。停止失败时活跃状态和失败记录可以同时存在。
        self._completed_traces: dict[str, list[TraceRecord]] = {}

        # 本次 Python 进程生命周期内，已成功完成 Trace 环境准备的设备。
        self._environment_ready_devices: set[str] = set()

    def _get_device_lock(self, serial: str) -> threading.Lock:
        """获取指定设备的独立操作锁。"""

        if self._bound_serial is not None and serial != self._bound_serial:
            raise ValueError(f"Trace 采集器已绑定设备 {self._bound_serial}，无法操作设备 {serial}")

        with self._device_locks_lock:
            if serial not in self._device_locks:
                self._device_locks[serial] = threading.Lock()

            return self._device_locks[serial]

    def _ensure_environment(self, serial: str) -> None:
        """
        确保指定设备的 Trace 环境已准备完成。

        调用方必须已经持有该设备对应的 device_lock。

        Raises:
            RuntimeError: Trace 环境准备失败。
        """

        with self._state_lock:
            if serial in self._environment_ready_devices:
                return

        try:
            setup_trace_environment(serial)
        except Exception as e:
            raise RuntimeError(f"[{serial}] Trace 环境设置失败") from e

        with self._state_lock:
            self._environment_ready_devices.add(serial)

        self.logger.debug("[%s] Trace 环境设置成功", serial)

    def start_trace(
        self, serial: str, name: str | None = None, *, description: str = ""
    ) -> str | None:
        """手动启动跟踪。

        serial 为设备序列号，name 为可选短名，description 为动作说明。
        返回设备端 Trace 路径或 None；同一设备不能重复启动。
        成功路径以 .pftrace 结尾，已有活动 Trace 或启动失败时返回 None。
        """

        device_lock = self._get_device_lock(serial)

        with device_lock:
            if name is None:
                name = f"{time.time_ns()}"
            trace_path = f"{PHONE_TRACE_DIR}/{name}.pftrace"
            with self._state_lock:
                active_trace = self._active_traces.get(serial)

            try:
                if active_trace is not None:
                    raise RuntimeError(f"已有活跃 Trace：{active_trace.trace_path}")
                self._ensure_environment(serial)

                adb_dev = adbutils.adb.device(serial)
                start_time = time.time()
                perfetto_pid = start_perfetto(adb_dev, trace_path)
            except Exception as exc:
                failed = TraceRecord(
                    trace_path, None, serial, description, time.time(), error=f"启动失败：{exc}",
                )
                with self._state_lock:
                    self._completed_traces.setdefault(serial, []).append(failed)
                self.logger.exception("[%s] Trace 启动失败：path=%s", serial, trace_path)
                return None

            with self._state_lock:
                self._active_traces[serial] = TraceRecord(
                    trace_path, perfetto_pid, serial, description, start_time,
                )
            self.logger.debug("[%s] Trace 启动成功：path=%s, pid=%s", serial, trace_path, perfetto_pid)
            return trace_path

    def stop_trace(self, serial: str) -> str | None:
        """手动停止跟踪。

        按 serial 设备序列号停止，建议在 finally 中调用；成功返回路径。
        停止失败时先检查活动状态，不能假定采集已结束。
        确认进程退出后释放活动状态。失败原因可从 completed_trace_records 读取。
        无活动 Trace 或停止失败时返回 None。
        """

        path, _ = self._stop_trace(serial, recover=False)
        return path

    def recover_trace(self, serial: str) -> bool:
        """在采集范围结束后收尾遗留的 Trace，未正常结束的采样按失败记录。

        确认无活跃采集时返回 True。返回 False 时保留跟踪状态，避免覆盖仍在写入的文件。
        """
        _, stopped = self._stop_trace(serial, recover=True)
        return stopped

    def _stop_trace(self, serial: str, *, recover: bool, discard: bool = False) -> tuple[str | None, bool]:
        """分别返回完整产物路径和原采集进程是否已退出。"""
        with self._get_device_lock(serial):
            with self._state_lock:
                active = self._active_traces.get(serial)
            if active is None:
                return None, True

            stopped = True
            error = "停止失败：采集未按时结束，已在清理时停止" if recover else None
            try:
                assert active.perfetto_pid is not None
                stop_perfetto(
                    device=adbutils.adb.device(serial),
                    perfetto_pid=active.perfetto_pid, trace_path=active.trace_path,
                )
            except Exception as exc:
                stopped = isinstance(exc, IncompleteTraceError)
                error = f"停止失败：{exc}"
                self.logger.exception("[%s] Trace 停止异常：path=%s", serial, active.trace_path)

            # 一旦错过停止时点，重试仅用于释放设备，不能补记成功或重复归档。
            end = time.time() if stopped else None
            record = replace(
                active, error=active.error or error, end_time=end,
                duration_seconds=round(end - active.start_time, 3) if end is not None else None,
                discarded=discard and error is None,
            )
            with self._state_lock:
                if stopped:
                    del self._active_traces[serial]
                else:
                    self._active_traces[serial] = record
                if active.error is None:
                    self._completed_traces.setdefault(serial, []).append(record)
            return (None if record.error else record.trace_path), stopped

    def is_trace_active(self, serial: str) -> bool:
        """查询跟踪状态。

        serial 为设备序列号，返回框架是否仍管理该设备的活动采集。
        """

        with self._state_lock:
            return serial in self._active_traces

    def get_active_trace_path(self, serial: str) -> str | None:
        """获取当前跟踪文件路径。

        serial 为设备序列号，返回设备端路径，无活动采集返回 None。
        """

        with self._state_lock:
            active_trace = self._active_traces.get(serial)
            return active_trace.trace_path if active_trace else None

    def get_active_trace_pid(self, serial: str) -> int | None:
        """获取当前采集进程号。

        serial 为设备序列号，返回 Perfetto PID，无活动采集返回 None。
        """

        with self._state_lock:
            active_trace = self._active_traces.get(serial)
            return active_trace.perfetto_pid if active_trace else None

    def stop_all(self) -> None:
        """停止全部跟踪。

        影响所有托管设备，仅结束当前设备时使用 stop_trace(serial)。
        """

        with self._state_lock:
            serials = list(self._active_traces.keys())

        for serial in serials:
            self.stop_trace(serial)

        self.logger.debug("所有设备的 Trace 停止操作已执行。")

    def pull_trace_directory(self, serial: str, local_dir: str | Path) -> Path | None:
        """拉取跟踪目录。

        serial 为设备序列号，将设备端 Trace 目录复制到电脑 local_dir，返回本地路径或 None。
        不会自动停止采集，调用方应先确认 Trace 已停止。
        """

        device_lock = self._get_device_lock(serial)

        with device_lock:
            if self.is_trace_active(serial):
                self.logger.warning("[%s] 仍有活跃 Trace，跳过拉取", serial)
                return None
            try:
                local_dir = Path(local_dir)
                local_dir.mkdir(parents=True, exist_ok=True)

                adb_dev = adbutils.adb.device(serial)

                # 拉取 PHONE_TRACE_DIR 整个目录。
                # 通常结果为：
                # local_dir / <PHONE_TRACE_DIR 最后一层目录名>
                adb_dev.sync.pull(f"{PHONE_TRACE_DIR}/.", str(local_dir), exist_ok=True)

                self.logger.debug(
                    "[%s] Trace 文件拉取成功：remote=%s, local=%s",
                    serial,
                    PHONE_TRACE_DIR,
                    local_dir,
                )

                return local_dir

            except Exception:
                self.logger.exception(
                    "[%s] Trace 目录拉取失败：remote=%s, local=%s",
                    serial,
                    PHONE_TRACE_DIR,
                    local_dir,
                )
                return None

    def clean_device_traces(self, serial: str) -> bool:
        """清理设备跟踪目录。

        serial 为设备序列号，删除指定设备采集目录中的 .pftrace 文件，返回是否成功。
        确保目录内没有仍在写入或待保存的文件。
        """

        device_lock = self._get_device_lock(serial)

        with device_lock:
            if self.is_trace_active(serial):
                self.logger.warning("[%s] 仍有活跃 Trace，跳过目录清理", serial)
                return False
            try:
                # PHONE_TRACE_DIR 是框架内部固定目录，不来自外部请求。
                output = AdbCommands(serial).shell_checked(f"rm -f {PHONE_TRACE_DIR}/*.pftrace")

                self.logger.debug(
                    "[%s] Trace 目录清理完成：dir=%s, output=%s",
                    serial,
                    PHONE_TRACE_DIR,
                    output,
                )

                return True

            except Exception:
                self.logger.exception(
                    "[%s] Trace 目录清理失败：dir=%s", serial, PHONE_TRACE_DIR
                )
                return False

    def delete_trace(self, serial: str, trace_path: str) -> bool:
        """删除单个跟踪文件。

        serial 为设备序列号，trace_path 为设备端路径，返回是否成功；先确认产物已保存。
        """

        device_lock = self._get_device_lock(serial)

        with device_lock:
            if self.get_active_trace_path(serial) == trace_path:
                self.logger.warning("[%s] 跳过删除活跃 Trace：%s", serial, trace_path)
                return False
            try:
                # trace_path 由 start_trace 内部生成；此处仍使用 quote 避免 shell 解析风险。
                AdbCommands(serial).shell_checked(f"rm -f {shlex.quote(trace_path)}")

                self.logger.debug("[%s] Trace 文件删除成功：path=%s", serial, trace_path)
                return True

            except Exception:
                self.logger.exception(
                    "[%s] Trace 文件删除失败：path=%s", serial, trace_path
                )
                return False

    def completed_trace_records(self, serial: str) -> tuple[TraceRecord, ...]:
        """读取待归档的采集记录。

        返回该设备本次快照，记录的 error 非空表示采集失败，持久化后再确认清理。
        """
        with self._state_lock:
            return tuple(self._completed_traces.get(serial, ()))

    def acknowledge_trace_records(self, serial: str, records: tuple[TraceRecord, ...]) -> None:
        """确认记录已保存。

        serial 为设备序列号，records 传持久化成功的原快照；只移除对应记录，保留之后新完成记录。
        """
        with self._state_lock:
            remaining = list(self._completed_traces.get(serial, ()))
            for record in records:
                if record in remaining:
                    remaining.remove(record)
            if remaining:
                self._completed_traces[serial] = remaining
            else:
                self._completed_traces.pop(serial, None)

    @contextmanager
    def collect(
        self,
        serial: str,
        name: str | None = None,
        *,
        description: str = "",
        delete_on_error: bool = True,
    ) -> Generator[str, None, None]:
        """在操作期间采集 Trace。

        用 with tracer.collect(serial, name="action", description="动作说明") as trace_path
        包围待测操作；serial 为设备序列号，name 为不含 .pftrace 后缀的可选短名。
        进入时启动并产出设备端 Trace 路径，退出时停止；启动失败或已有活动 Trace 时抛出 RuntimeError。
        停止失败会写入 completed_trace_records 的 error，保留业务动作的执行结果。
        with 内异常时先停止；delete_on_error=True 才删除本次已停止的 Trace，随后继续抛出原异常。
        """

        trace_path = self.start_trace(serial=serial, name=name, description=description)

        if trace_path is None:
            raise RuntimeError(f"[{serial}] Trace 启动失败，或已有活跃 Trace")

        try:
            yield trace_path

        except BaseException:
            # 先登记丢弃意图，设备端删除失败也不把本次操作交给分析。
            stopped_trace_path, _ = self._stop_trace(serial, recover=False, discard=delete_on_error)

            if delete_on_error and stopped_trace_path is not None:
                self.delete_trace(serial=serial, trace_path=stopped_trace_path)

            # 必须继续抛出原始异常，确保 pytest 正确标记用例失败。
            raise

        else:
            self.stop_trace(serial)
