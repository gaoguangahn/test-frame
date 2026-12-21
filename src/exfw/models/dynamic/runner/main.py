"""管理并行设备子进程，共享同一报告任务并在最后冻结。"""
from __future__ import annotations

import argparse
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .config import DynamicRunnerConfig, DynamicRunnerTask, load_dynamic_runner_plan
from .terminal import Terminal
from ..upload.service import ReportClient, new_task
from .result import TaskResultStore
from exfw.models.dynamic.result.execution_html import generate_execution_html
from exfw.project_config import find_project_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="动态模型多 testbed runner")
    parser.add_argument(
        "--project-config",
        default=None,
        help="项目 YAML 路径；默认从当前目录向上查找 project.yaml。",
    )

    args = parser.parse_args(argv)

    try:
        config_path = args.project_config or find_project_config(Path.cwd())
        runner_config, tasks = load_dynamic_runner_plan(config_path)
    except Exception as error:
        print(f"[dynamic-runner] 启动检查失败：{error}", file=sys.stderr)
        return 2

    if not tasks:
        print("[dynamic-runner] 未发现可执行 testbed。", file=sys.stderr)
        return 2

    try:
        # 任务名由测试人员指定，目录已存在时不覆盖也不自动改名。
        runner_config.output_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        print(f"[dynamic-runner] 任务目录已存在，请修改 execution.name：{runner_config.output_dir}", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"[dynamic-runner] 无法创建本次输出目录：{error}", file=sys.stderr)
        return 2
    runner_logger = logging.getLogger("exfw.runner")
    runner_logger.setLevel(logging.INFO)
    runner_logger.propagate = False
    handler = logging.FileHandler(runner_config.output_dir / "runner.log", mode="w", encoding="utf-8")
    handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    runner_logger.addHandler(handler)
    started_at = time.time()
    print(f"[dynamic-runner] 开始执行：config={runner_config.config_path}, case_dir={runner_config.case_dir}, "
          f"output_dir={runner_config.output_dir}, tasks={len(tasks)}", flush=True)
    terminal = Terminal(tasks)
    store = None
    try:
        store = TaskResultStore(runner_config, tasks, started_at)
        if runner_config.processing.upload_enabled:
            store.data["report_task"] = new_task(runner_config.model, runner_config.report_name, started_at,
                                                 runner_config.task_id, result_dir=runner_config.result_dir)
            store.save()
        runner_logger.info("开始执行 config=%s tasks=%s", runner_config.config_path, len(tasks))
        results = run_tasks(runner_config=runner_config, tasks=tasks, terminal=terminal, store=store)
        results.sort(key=lambda result: next(i for i, task in enumerate(tasks) if task.main_serial == result["main_serial"]))
        terminal.summary(results, runner_config.output_dir)
        failed = any(result["exit_code"] != 0 for result in results)
        store.finish("failed" if failed else "completed")
        if store.data.get("report_task"):
            _finish_report(store, runner_logger)
        _write_execution_report(runner_config.output_dir, runner_logger)
        _write_performance_report(runner_config, runner_logger)
        print(f"[dynamic-runner] 执行完成：结果文件：{store.path}", flush=True)
        runner_logger.info("执行完成 result=%s", store.path)
        return 1 if failed else 0
    except (Exception, KeyboardInterrupt) as error:
        runner_logger.exception("runner 异常中断")
        print(f"\n[dynamic-runner] 异常中断：{error or type(error).__name__}；详情：{runner_config.output_dir / 'runner.log'}", file=sys.stderr, flush=True)
        if store is not None:
            try:
                store.finish("interrupted")
                terminal.summary(store.data["tasks"], runner_config.output_dir)
                _write_execution_report(runner_config.output_dir, runner_logger)
            except Exception:
                runner_logger.exception("异常收尾失败")
        return 130 if isinstance(error, KeyboardInterrupt) else 1
    finally:
        runner_logger.removeHandler(handler)
        handler.close()


def _finish_report(store, logger):
    """只有全部设备完成提交才冻结。网络故障时保留本地结果供补传。"""
    try:
        states = [(t.get("processing") or {}).get("report", {}).get("status") for t in store.data["tasks"]]
        if any(state not in ("completed", "partial") for state in states):
            raise RuntimeError("存在上传失败或未结束的设备，未冻结任务，请查看各设备 session_result.json")
        status = "partial" if "partial" in states else "completed"
        with closing(ReportClient()) as client:
            rid = client.finish(store.data["report_task"]["id"], status, store.data["stopped_at"])
        store.data["report"] = dict(status=status, report_id=rid)
        print(f"[dynamic-runner] 报告上传完成 report_id={rid} status={status}", flush=True)
    except Exception as error:
        logger.exception("上传报告失败")
        store.data["report"] = dict(status="failed", error=str(error))
        print(f"[dynamic-runner] 报告上传失败 {error}", file=sys.stderr, flush=True)
    store.save()


def _write_execution_report(output_dir, logger):
    """报告生成失败只影响展示，不改变已完成的测试结果。"""
    try:
        path = generate_execution_html(output_dir)
        logger.info("执行结果页面：%s", path)
        print(f"[dynamic-runner] 执行结果页面：{path}", flush=True)
    except Exception as error:
        logger.exception("生成执行结果页面失败")
        print(f"[dynamic-runner] 执行结果页面生成失败：{error}；详情：{output_dir / 'runner.log'}", file=sys.stderr, flush=True)


def _write_performance_report(config: DynamicRunnerConfig, logger: logging.Logger) -> None:
    if not config.generate_report:
        return
    if not config.processing.analysis_enabled:
        message = "跳过性能报告：本批次已关闭解析"
    else:
        from ..report.data.report_dataset import NoReportData

        # 子进程均已退出，将工作表和 Trace 归档明细写入批次日志。
        details = StringIO()
        warnings = StringIO()
        try:
            from ..report.report_generate import generate_performance_report

            with redirect_stdout(details), redirect_stderr(warnings):
                path = generate_performance_report(
                    config.output_dir, config.output_dir / "performance_report.xlsx",
                    source="local", require_metrics=True,
                )
            message = f"性能报告：{path}"
            if warnings.getvalue():
                message += "（生成过程有警告，详见 runner.log）"
        except NoReportData as error:
            message = f"跳过性能报告：{error}"
        except Exception as error:
            logger.exception("生成性能报告失败")
            print(f"[dynamic-runner] 性能报告生成失败：{error}；详情：{config.output_dir / 'runner.log'}",
                  file=sys.stderr, flush=True)
            return
        finally:
            if details.tell():
                logger.info("性能报告生成明细\n%s", details.getvalue().rstrip())
            if warnings.tell():
                logger.warning("性能报告生成警告\n%s", warnings.getvalue().rstrip())
    logger.info(message)
    print(f"[dynamic-runner] {message}", flush=True)


def run_tasks(*, runner_config: DynamicRunnerConfig, tasks: list[DynamicRunnerTask],
              terminal: Terminal | None = None, store: TaskResultStore | None = None) -> list[dict[str, Any]]:
    """并行运行子进程；异常时终止并等待已启动的进程。"""
    terminal = terminal or Terminal(tasks)
    logger = logging.getLogger("exfw.runner")
    started = []
    results = []
    try:
        for task in tasks:
            command = build_pytest_command(runner_config=runner_config, task=task)
            logger.info("启动 testbed=%s serial=%s command=%s", task.testbed_name, task.main_serial, command)
            progress_handle = tempfile.NamedTemporaryFile(prefix="exfw-progress-", suffix=".jsonl", delete=False)
            progress_path = Path(progress_handle.name)
            progress_handle.close()
            env = os.environ.copy()
            env.update(EXFW_RUNNER_MODE="1", EXFW_PROGRESS_FILE=str(progress_path), PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
            started_at = time.time()
            # 临时文件可收集诊断输出，子进程不会因管道写满而阻塞。
            output = None
            try:
                output = tempfile.TemporaryFile(mode="w+b")
                process = subprocess.Popen(command, cwd=str(runner_config.project_root), stdout=output, stderr=subprocess.STDOUT, env=env)
            except Exception as error:
                if output is not None:
                    output.close()
                progress_path.unlink(missing_ok=True)
                logger.exception("启动设备子进程失败 serial=%s", task.main_serial)
                print(f"[{task.main_serial}] 启动失败：{error}；详情：{runner_config.output_dir / 'runner.log'}", file=sys.stderr, flush=True)
                terminal.finish(task.main_serial, 1)
                result = {"testbed": task.testbed_name, "main_serial": task.main_serial,
                          "output_dir": _to_runner_relative_path(task.output_dir, runner_config.output_dir),
                          "session_result": _to_runner_relative_path(task.output_dir / "session_result.json", runner_config.output_dir),
                          "command": command, "exit_code": 1, "duration_seconds": 0, "processing": None,
                          "status": "failed", "error": str(error)}
                results.append(result)
                if store:
                    store.update(task.main_serial, **{k: v for k, v in result.items() if k != "main_serial"})
                continue
            entry = (task, process, started_at, command, output, progress_path)
            started.append(entry)
            if store:
                store.update(task.main_serial, status="running", command=command)
        pending = list(started)
        offsets = {task.main_serial: 0 for task, *_ in started}
        while pending:
            for entry in pending[:]:
                task, process, started_at, command, output, progress_path = entry
                exit_code = process.poll()
                with progress_path.open("r", encoding="utf-8") as stream:
                    stream.seek(offsets[task.main_serial])
                    while True:
                        position = stream.tell()
                        line = stream.readline()
                        if not line or not line.endswith("\n"):
                            stream.seek(position)
                            break
                        terminal.event(task.main_serial, json.loads(line))
                    offsets[task.main_serial] = stream.tell()
                if exit_code is None:
                    continue
                progress_path.unlink(missing_ok=True)
                duration = round(time.time() - started_at, 3)
                processing = None
                session_data = {}
                session_file = task.output_dir / "session_result.json"
                if session_file.is_file():
                    try:
                        session_data = json.loads(session_file.read_text(encoding="utf-8"))
                        processing = session_data.get("extensions", {}).get("dynamic_model", {}).get("processing")
                    except (OSError, ValueError, AttributeError):
                        logger.exception("读取处理状态失败：%s", session_file)
                result = {"testbed": task.testbed_name, "main_serial": task.main_serial,
                          "output_dir": _to_runner_relative_path(task.output_dir, runner_config.output_dir),
                          "session_result": _to_runner_relative_path(session_file, runner_config.output_dir),
                          "command": command, "exit_code": exit_code, "duration_seconds": duration,
                          "processing": processing, "status": ("passed" if exit_code == 0 else
                              "failed" if exit_code == 1 and session_data.get("exitstatus") is not None else "interrupted")}
                if result["status"] == "interrupted" or (
                    exit_code != 0 and not (task.output_dir / "execution.log").is_file()
                ):
                    _log_child_diagnostics(logger, task.main_serial, exit_code, output)
                output.close()
                terminal.finish(task.main_serial, exit_code, interrupted=result["status"] == "interrupted")
                results.append(result)
                logger.info("任务结束 serial=%s exit_code=%s duration=%s", task.main_serial, exit_code, duration)
                if store:
                    store.update(task.main_serial, **{k: v for k, v in result.items() if k != "main_serial"})
                pending.remove(entry)
            if pending:
                time.sleep(0.1)
        return results
    finally:
        for task, process, _, _, output, progress_path in started:
            if process.poll() is None:
                logger.warning("终止未完成的子进程 serial=%s", task.main_serial)
                try:
                    process.terminate()
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                except OSError:
                    logger.exception("终止子进程失败 serial=%s", task.main_serial)
            if not output.closed:
                try:
                    _log_child_diagnostics(logger, task.main_serial, process.poll(), output)
                finally:
                    output.close()
            progress_path.unlink(missing_ok=True)


def _log_child_diagnostics(logger, serial, exit_code, output):
    """将异常退出子进程最后一段终端输出写入批次日志。"""
    try:
        size = output.seek(0, os.SEEK_END)
        offset = max(0, size - 64 * 1024)
        output.seek(offset)
        details = output.read().decode("utf-8", errors="replace").strip()
    except OSError:
        logger.exception("读取子进程诊断失败 serial=%s exit_code=%s", serial, exit_code)
        return
    if offset:
        details = f"（仅保留最后 64 KiB）\n{details}"
    logger.error("pytest 子进程异常结束 serial=%s exit_code=%s\n%s", serial, exit_code, details)


def build_pytest_command(
    *,
    runner_config: DynamicRunnerConfig,
    task: DynamicRunnerTask,
) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-p",
        "exfw.models.dynamic.dynamic_pytest.progress_events",
        str(runner_config.case_dir),
        "--project-config",
        str(runner_config.config_path),
        "--testbed",
        task.testbed_name,
    ]

    command.extend(["--task-id", runner_config.task_id])
    return command


def _to_runner_relative_path(path: Path, runner_output_dir: Path) -> str:
    """将 runner 产物路径保存为相对 runner 输出目录的可迁移路径。"""

    try:
        return path.relative_to(runner_output_dir).as_posix()
    except ValueError:
        return path.as_posix()


if __name__ == "__main__":
    raise SystemExit(main())
