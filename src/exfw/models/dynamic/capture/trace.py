from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from exfw.aw.trace.collector import TraceCollector, TraceRecord
from exfw.pytest_framework.core.path import safe_path_name
from exfw.pytest_framework.core.time_context import CaseTimeContext


def prepare_traces(collector: TraceCollector, serial: str) -> tuple[int, bool]:
    """保留前一用例尚未确认的记录，本次仅归档偏移量之后的采集。"""
    ready = collector.recover_trace(serial)
    offset = len(collector.completed_trace_records(serial))
    return offset, ready and collector.clean_device_traces(serial=serial)


def finish_traces(
    collector: TraceCollector, serial: str, offset: int,
    traces_dir: Path, root_dir: Path, time_context: CaseTimeContext | None, *, capture: dict,
) -> tuple[TraceRecord, ...]:
    """只清点本次应保留的文件。调用方保存清单后再确认原始记录。"""
    stopped = collector.recover_trace(serial)
    pulled = collector.pull_trace_directory(serial=serial, local_dir=traces_dir) if stopped else None
    snapshot = collector.completed_trace_records(serial)[offset:]
    if pulled is None:
        capture["errors"].append({
            "name": "trace", "stage": "pull", "error": "Trace 目录拉取失败" if stopped else "Trace 尚未停止",
        })

    convert = time_context.convert_timestamp if time_context else lambda value: value
    for record in snapshot:
        name = Path(record.trace_path).name
        local_file = traces_dir / name
        error = record.error
        if not record.discarded and not error and pulled is not None:
            if not local_file.is_file():
                error = "Trace 文件缺失"
            elif not local_file.stat().st_size:
                error = "Trace 文件为空"
        if error:
            capture["errors"].append({"name": "trace", "stage": "collect", "trace": name, "error": error})

        interval = {
            "name": name, "description": record.description,
            "start_time": convert(record.start_time), "end_time": convert(record.end_time),
            "duration_seconds": record.duration_seconds,
            "time_source": time_context.time_source if time_context else "pc_realtime",
            "time_context": time_context.to_dict() if time_context else None,
        }
        if record.discarded or error or pulled is None:
            # 报告仍需要操作时间线，未交付的 Trace 不提供文件路径。
            capture.setdefault("trace_intervals", []).append(interval)
        else:
            interval["path"] = local_file.relative_to(root_dir).as_posix()
            capture["traces"].append(interval)
    return snapshot


class DynamicTraceCollector:
    """动态模型 TraceCollector 命名代理。

    自动补齐 <case>_loop<round>_<name> 前缀。停采时不持有底层采集器。
    """

    def __init__(
        self,
        *,
        collector: TraceCollector | None,
        case_name: str,
        round_no: int,
    ) -> None:
        self._collector = collector
        self._case_name = safe_path_name(_normalize_case_name(case_name), max_length=80)
        self._round_no = round_no

    def build_trace_name(self, name: str | None) -> str | None:
        """预览最终 Trace 名称。

        传短名得到带用例名与执行轮次前缀的名称，传 None 保留底层默认命名。
        采集时直接传短名即可，已带当前前缀的名称不会重复加前缀。
        """

        if name is None:
            return None

        raw_name = str(name)
        prefix = f"{self._case_name}_loop{self._round_no}_"

        # 兼容已经按新规则写完整名称的旧/临时代码，避免重复加前缀。
        if raw_name.startswith(prefix):
            return safe_path_name(raw_name, max_length=120)

        short_name = safe_path_name(raw_name, max_length=80)
        return safe_path_name(f"{prefix}{short_name}", max_length=120)

    @contextmanager
    def collect(
        self,
        serial: str,
        name: str | None = None,
        *,
        description: str = "",
        delete_on_error: bool = True,
    ) -> Generator[str | None, None, None]:
        """采集一个连续业务场景。

        参数同 AW TraceCollector.collect。传主机序列号和短名称，框架自动添加用例名
        与执行轮次前缀。同页连续滑动可在同一块内循环，每个独立采集块使用不同短名。
        开启时返回 Trace 路径，delete_on_error 控制异常时是否删除 Trace。
        停采时返回 None，仍执行块内动作并传递异常。

        Example:
            with self.tracer.collect(self.device.serial, "AppLaunch1", description="启动百度"):
                self.device.start_app("百度")
                time.sleep(3)
        """

        if self._collector is None:
            yield None
            return

        with self._collector.collect(
            serial=serial,
            name=self.build_trace_name(name),
            description=description,
            delete_on_error=delete_on_error,
        ) as trace_path:
            yield trace_path

    def start_trace(
        self,
        serial: str,
        name: str | None = None,
        *,
        description: str = "",
    ) -> str | None:
        """手动开启采集。

        传主机 serial 和短名 name，自动添加用例名与执行轮次前缀。
        例如 self.tracer.start_trace(self.device.serial, "AppLaunch1")。
        返回 Trace 路径，停采或启动失败返回 None。调用方应在 finally 中调用
        self.tracer.stop_trace(self.device.serial)。参数语义同 AW TraceCollector.start_trace。
        """

        if self._collector is None:
            return None
        return self._collector.start_trace(
            serial=serial,
            name=self.build_trace_name(name),
            description=description,
        )

    def stop_trace(self, serial: str) -> str | None:
        """手动结束主机 Trace，返回设备端路径。停采或没有成功停止时返回 None。"""
        if self._collector is None:
            return None
        return self._collector.stop_trace(serial)

    def __getattr__(self, name: str) -> Any:
        """未覆写的方法透传给底层 TraceCollector。"""

        return getattr(self._collector, name)


def _normalize_case_name(case_name: str) -> str:
    """转换用于 trace 文件名的用例名，去掉 pytest 方法名前缀 test_。"""

    if case_name.startswith("test_"):
        return case_name[5:]

    return case_name
