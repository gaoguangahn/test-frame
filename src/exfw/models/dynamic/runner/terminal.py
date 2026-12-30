"""动态 runner 的实时状态与最终汇总。"""
from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import shutil
import sys
import tempfile

from exfw.pytest_framework.core.failure import summary as failure_summary
from ..result.models import capture_manifest

_logger = logging.getLogger("exfw.runner")


def display(action, *args, **kwargs):
    """终端不可写或显示数据异常时，任务仍按子进程的退出状态结算。"""
    try:
        action(*args, **kwargs)
    except Exception as error:
        _logger.warning("终端显示失败：%s", error)


class ProgressFile:
    """一台设备的临时进度流，故障只影响该设备的实时显示。"""

    def __init__(self, serial, env):
        self.serial = serial
        self.path = None
        self.offset = 0
        env.pop("EXFW_PROGRESS_FILE", None)
        try:
            with tempfile.NamedTemporaryFile(prefix="exfw-progress-", suffix=".jsonl", delete=False) as stream:
                self.path = Path(stream.name)
            env["EXFW_PROGRESS_FILE"] = str(self.path)
        except OSError as error:
            _logger.warning("创建进度文件失败 serial=%s：%s", serial, error)

    def read(self, terminal):
        if self.path is None or self.offset is None:
            return
        try:
            with self.path.open("rb") as stream:
                stream.seek(self.offset)
                # 仅消费完整行。子进程仍在追加时，下一次从未完成行开头重读。
                while (line := stream.readline()).endswith(b"\n"):
                    self.offset = stream.tell()
                    try:
                        event = json.loads(line)
                    except (ValueError, RecursionError) as error:
                        _logger.warning("跳过损坏的进度事件 serial=%s：%s", self.serial, error)
                        continue
                    display(terminal.event, self.serial, event)
        except OSError as error:
            self.offset = None
            _logger.warning("读取进度文件失败 serial=%s：%s", self.serial, error)

    def close(self):
        if self.path is not None:
            try:
                self.path.unlink(missing_ok=True)
            except OSError as error:
                _logger.warning("清理进度文件失败 serial=%s：%s", self.serial, error)


@dataclass
class DeviceProgress:
    serial: str
    total: int | None = None
    completed: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    current: str = "等待收集用例"
    round_no: int = 0
    done: bool = False
    exit_code: int | None = None
    failures: dict[tuple[int, str], str] = field(default_factory=dict)

    def update(self, event):
        kind = event.get("event")
        if kind == "collected":
            self.total = event["total"]
            self.current = "等待执行"
        elif kind == "start":
            self.current = event["nodeid"]
            self.round_no = event["round"]
        elif kind == "finish":
            self.completed += 1
            result = event.get("outcome")
            if result == "PASSED":
                self.passed += 1
            elif result == "FAILED":
                self.failed += 1
                self.failures[event["round"], event["nodeid"]] = failure_summary(event.get("failure"))
            elif result == "SKIPPED":
                self.skipped += 1
            self.current = ("用例已结束，等待收尾" if self.total is not None and
                            self.completed >= self.total else "等待下一用例")


def _supports_refresh(stream):
    try:
        if not stream.isatty() or os.environ.get("TERM") == "dumb":
            return False
        if os.name != "nt":
            return True
        import ctypes
        handle = ctypes.windll.kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint()
        return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)) and
                    ctypes.windll.kernel32.SetConsoleMode(handle, mode.value | 4))
    except (AttributeError, OSError, ValueError):
        return False


def _capture_issues(record, round_no, label):
    dynamic = record.get("extensions", {}).get("dynamic_model", {})
    for issue in capture_manifest(dynamic).get("errors", []):
        target = issue.get("trace") or issue.get("name", "capture")
        reason = " ".join(issue["error"].splitlines())
        yield f"第 {round_no} 轮  {label}  {target} / {issue.get('stage', '—')}  {reason}"


class Terminal:
    def __init__(self, tasks, stream=None):
        self.stream = stream or sys.stdout
        self.states = {task.main_serial: DeviceProgress(task.main_serial) for task in tasks}
        self.refresh = _supports_refresh(self.stream)
        self._lines = 0
        self._latest_failure = None

    def event(self, serial, event):
        state = self.states[serial]
        state.update(event)
        kind = event.get("event")
        reason = ""
        if kind == "finish" and event.get("outcome") == "FAILED":
            reason = state.failures[event["round"], event["nodeid"]]
            self._latest_failure = (serial, event["round"], event["nodeid"], reason)
        if self.refresh:
            self.render()
        elif kind in ("start", "finish"):
            result = "RUNNING" if kind == "start" else event.get("outcome", "UNKNOWN")
            if reason:
                result += f" | {reason}"
            print(f"[{serial}] round {event['round']} | {event['nodeid']} | {result}", file=self.stream, flush=True)
        elif kind == "collected":
            print(f"[{serial}] 计划执行 {state.total} 次用例", file=self.stream, flush=True)

    def finish(self, serial, exit_code, *, status):
        state = self.states[serial]
        state.done, state.exit_code = True, exit_code
        if status == "completed":
            state.current = "已完成（存在失败用例）" if exit_code == 1 else "已完成"
        else:
            label = "已中断" if status == "interrupted" else "执行失败"
            state.current = f"{label} (exit={exit_code})"
        if self.refresh:
            self.render()
        else:
            print(f"[{serial}] {state.current}", file=self.stream, flush=True)

    def render(self):
        if not self.refresh:
            return
        if self._lines:
            self.stream.write(f"\x1b[{self._lines}A")
        lines = []
        for state in self.states.values():
            if state.total is None:
                progress = "[等待收集]"
            else:
                ratio = min(state.completed / state.total, 1) if state.total else 0
                width = 16
                filled = int(ratio * width)
                progress = f"[{'#' * filled}{'-' * (width - filled)}] {ratio:5.0%} {state.completed}/{state.total}"
            lines.append(f"{state.serial} {progress} 通过:{state.passed} 失败:{state.failed} 跳过:{state.skipped} | 轮次:{state.round_no} {state.current}")
        if self._latest_failure:
            serial, round_no, nodeid, reason = self._latest_failure
            lines.append(f"最近失败: {serial} 第 {round_no} 轮 {nodeid}")
            if reason:
                lines.append("原因: " + reason)
        else:
            lines.append("最近失败: 无")
        # 防止自动换行导致光标回移行数不正确（中文字符可能占两列）。
        columns = max(20, shutil.get_terminal_size((100, 24)).columns)
        for line in lines:
            visible = ''
            size = 0
            for char in line:
                char_width = 2 if ord(char) > 0x2fff else 1
                if size + char_width >= columns:
                    break
                visible += char
                size += char_width
            self.stream.write("\r\x1b[2K" + visible + "\n")
        self.stream.flush()
        self._lines = len(lines)

    def summary(self, results, output_dir):
        # 汇总开始后，进度区留在终端历史中，不再回移光标。
        self.refresh = False
        print("\n================ 测试汇总 ================", file=self.stream)
        for result in results:
            serial = result["main_serial"]
            state = self.states[serial]
            # 进度事件已经确认的失败，即使没写入 session 也应列出。
            failed_cases = dict(state.failures)
            task_dir = Path(output_dir) / result["output_dir"]
            execution_log = task_dir / "execution.log"
            try:
                data = json.loads((task_dir / "session_result.json").read_text(encoding="utf-8"))
                summary = data.get("summary") or {}
                capture_issues = []
                for round_data in data.get("rounds", []):
                    number = round_data.get("round")
                    capture_issues.extend(_capture_issues(round_data, number, "轮次日志"))
                    for case in round_data.get("cases", []):
                        nodeid = case.get("nodeid") or case.get("case_name") or "?"
                        capture_issues.extend(_capture_issues(case, number, nodeid))
                        if case.get("outcome") == "failed":
                            key = (number, nodeid)
                            failed_cases[key] = failure_summary(case.get("failure")) or failed_cases.get(key, "")
                failed_count = max(summary.get("failed", 0), len(failed_cases))
                print(f"设备 {serial}  通过 {summary.get('passed', 0)}  失败 {failed_count}  跳过 {summary.get('skipped', 0)}", file=self.stream)
                processing = data.get("extensions", {}).get("dynamic_model", {}).get("processing", {})
                count = processing.get("capture_errors", len(capture_issues))
                if count:
                    print(f"  采集异常 {count} 项，详情 {task_dir / 'session_result.json'}", file=self.stream)
                    for location in capture_issues:
                        print(f"    {location}", file=self.stream)
                for phase in ("analysis", "upload"):
                    counts = processing.get(phase, {})
                    if counts.get("failed") or counts.get("partial"):
                        failed = counts.get("failed", 0)
                        partial = counts.get("partial", 0)
                        print(f"  {phase} 处理异常，失败 {failed}，部分完成 {partial}；详情 {execution_log}", file=self.stream)
                if data.get("extensions", {}).get("dynamic_model", {}).get("processing_error"):
                    print("  解析或上传收尾异常，请查看运行日志", file=self.stream)
            except (OSError, ValueError, TypeError, AttributeError):
                print(f"设备 {serial}  无法读取 session 结果", file=self.stream)
            if failed_cases:
                print("  失败用例", file=self.stream)
                for (round_no, nodeid), reason in failed_cases.items():
                    print(f"  第 {round_no} 轮  {nodeid}", file=self.stream)
                    if reason:
                        print(f"    {reason}", file=self.stream)
            if result.get("error"):
                print(f"  {result['error']}", file=self.stream)
            if result["exit_code"] or result["status"] != "completed":
                details = execution_log if result["status"] == "completed" else Path(output_dir) / "runner.log"
                print(f"  pytest 退出码 {result['exit_code']}，详情 {details}", file=self.stream)
        self.stream.flush()
