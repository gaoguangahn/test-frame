"""采集文件作为观察来源，不另建日志子进程管理器或后台读取线程。"""

from __future__ import annotations

from contextlib import contextmanager
import math
from pathlib import Path
import re
import time

from exfw.aw.device.errors import InvalidArgumentError, OperationError
from exfw.aw.logcat import CmdRunner, ContinuousCollector

from ..analyse import DisplaySample, parse_display_line


def _number(name: str, value: float, *, allow_zero: bool = False) -> float:
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < 0 or (not allow_zero and value == 0)):
        raise InvalidArgumentError(f"{name} must be a finite {'nonnegative' if allow_zero else 'positive'} number")
    return float(value)


class DisplayLogs(ContinuousCollector):
    """单设备显示日志；mark() 在触发操作之前调用，等待只消费标记后的完整行。"""

    name = "display_logcat"

    def __init__(self, serial: str, output_dir: str | Path, logger=None):
        super().__init__(logger)
        self.serial = serial
        self.output_dir = Path(output_dir)
        self.path = self.output_dir / "display_logcat.log"
        self._runner: CmdRunner | None = None

    def start(self, serial: str | None = None, context: dict | None = None) -> None:
        if serial is not None and serial != self.serial:
            raise InvalidArgumentError("display logs target a different device")
        if self._runner is not None:
            raise OperationError("display log capture is already started")
        if context is not None:
            self.path = Path(self.build_path(context, "display_logcat.log"))
        runner = CmdRunner(
            str(self.path), ["adb", "-s", self.serial, "logcat", "-v", "threadtime", "-T", "1"],
            self.name, logger=self.logger,
        )
        runner.start()
        self._runner = runner

    def stop(self, serial: str | None = None, context: dict | None = None) -> str | None:
        if serial is not None and serial != self.serial:
            raise InvalidArgumentError("display logs target a different device")
        if self._runner is None:
            return None
        self._runner.stop()
        self._runner = None
        return str(self.path)

    def _ensure_running(self) -> None:
        if self._runner is None or not self._runner.is_running():
            raise OperationError("display log capture is not running")

    @contextmanager
    def recording(self):
        self.start()
        try:
            yield self
        finally:
            self.stop()

    def mark(self) -> int:
        """返回当前文件末尾的字节位置，触发操作前保存这个标记。"""
        self._ensure_running()
        return self.path.stat().st_size

    def _read(self, offset: int) -> tuple[list[DisplaySample], int]:
        if type(offset) is not int or offset < 0:
            raise InvalidArgumentError("since must be a nonnegative byte offset")
        if self.path.stat().st_size < offset:
            raise OperationError("display log file was truncated; take a new mark")
        with self.path.open("rb") as stream:
            # mark 可能落在尚未写完的一行内，这一行属于标记前的记录。
            skip_partial = False
            if offset:
                stream.seek(offset - 1)
                skip_partial = stream.read(1) != b"\n"
            stream.seek(offset)
            # 单轮读入限制，避免完整 logcat 在长运行时一次占用过多内存。
            chunk = stream.read(1024 * 1024)
        end = chunk.rfind(b"\n") + 1
        if not end:
            if len(chunk) == 1024 * 1024:
                raise OperationError("display log line exceeds 1 MiB")
            return [], offset
        complete = chunk[:end]
        if skip_partial:
            complete = complete[complete.find(b"\n") + 1:]
        lines = complete.decode("utf-8", errors="replace").splitlines()
        return [sample for line in lines for sample in parse_display_line(line)], offset + end

    def read_samples(self, *, since: int = 0) -> list[DisplaySample]:
        """读取已有完整日志，可在停止采集后用于分析。"""
        samples = []
        while True:
            batch, offset = self._read(since)
            samples.extend(batch)
            if offset == since:
                return samples
            since = offset

    def wait_brightness(
        self, expected: float | None = None, *, tolerance: float = 15,
        stable_for: float = 2, stability_tolerance: float = 1,
        timeout: float = 15, since: int | None = None,
    ) -> DisplaySample:
        """等待新亮度样本在稳定窗口内不显著变化，并可校验目标值。"""
        if expected is not None:
            _number("expected", expected, allow_zero=True)
        _number("tolerance", tolerance, allow_zero=True)
        _number("stability_tolerance", stability_tolerance, allow_zero=True)
        _number("stable_for", stable_for, allow_zero=True)
        _number("timeout", timeout)
        self._ensure_running()
        offset = self.mark() if since is None else since
        deadline = time.monotonic() + timeout
        latest = None
        stable_since = None
        minimum = maximum = 0.0
        while True:
            self._ensure_running()
            batch, offset = self._read(offset)
            now = time.monotonic()
            for sample in batch:
                if sample.kind != "brightness":
                    continue
                value = float(sample.value)
                if latest is None or max(maximum, value) - min(minimum, value) > stability_tolerance:
                    stable_since, minimum, maximum = now, value, value
                else:
                    minimum, maximum = min(minimum, value), max(maximum, value)
                latest = sample
            if (latest is not None and now - stable_since >= stable_for
                    and (expected is None or abs(float(latest.value) - expected) <= tolerance)):
                return latest
            if now >= deadline:
                raise OperationError(f"brightness wait timed out; latest={latest}, expected={expected}")
            time.sleep(min(0.1, deadline - now))

    def _wait_match(self, kind, predicate, *, timeout: float, since: int | None) -> DisplaySample:
        _number("timeout", timeout)
        self._ensure_running()
        offset = self.mark() if since is None else since
        deadline = time.monotonic() + timeout
        while True:
            self._ensure_running()
            batch, offset = self._read(offset)
            for sample in batch:
                if sample.kind == kind and predicate(sample.value):
                    return sample
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OperationError(f"no matching {kind} sample before timeout")
            time.sleep(min(0.1, remaining))

    def wait_ambient_lux(
        self, expected: float, *, tolerance: float = 1,
        timeout: float = 15, since: int | None = None,
    ) -> DisplaySample:
        """等待算法报告的 mAmbientLux 接近预期，不以文件读回代替生效判断。"""
        _number("expected", expected, allow_zero=True)
        _number("tolerance", tolerance, allow_zero=True)
        return self._wait_match(
            "ambient_lux", lambda value: abs(float(value) - expected) <= tolerance,
            timeout=timeout, since=since,
        )

    def wait_mode(self, mode: str, *, timeout: float = 15, since: int | None = None) -> DisplaySample:
        if not isinstance(mode, str) or not re.fullmatch(r"MODE_[A-Z0-9_]+", mode):
            raise InvalidArgumentError("mode must be a MODE_* log value")
        return self._wait_match("mode", lambda value: value == mode, timeout=timeout, since=since)
