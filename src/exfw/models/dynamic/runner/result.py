"""增量保存 runner 任务状态，使中断后仍能找到已生成的数据。"""
import time

from pytest import ExitCode

from exfw.common.json_file import atomic_write_json
from ..result.reader import load_session_result
from .config import DynamicRunnerConfig, DynamicRunnerTask


def task_outcome(config: DynamicRunnerConfig, task: DynamicRunnerTask, exit_code: int) -> dict:
    """判断测试床有没有正常执行到收尾，用例成败仍由 pytest 记录。"""
    status = "failed" if exit_code in (ExitCode.OK, ExitCode.USAGE_ERROR, ExitCode.NO_TESTS_COLLECTED) else "interrupted"
    try:
        session = load_session_result(task.output_dir)
        dynamic = session["extensions"]["dynamic_model"]
        if session["testbed"] != task.testbed_name or dynamic["task_id"] != config.task_id:
            raise ValueError("会话与本次批次或测试床不匹配")
        if not any(d["name"] == "main" and d["serial"] == task.main_serial for d in session["devices"]):
            raise ValueError("会话主设备与执行计划不匹配")
        if exit_code in (ExitCode.OK, ExitCode.TESTS_FAILED):
            if session["exitstatus"] != exit_code:
                raise ValueError("会话未正常结束或退出码不一致")
            if session["summary"]["total"] < 1:
                raise ValueError("会话没有用例执行记录")
            status = "completed"
        return {"status": status, "processing": dynamic.get("processing")}
    except (OSError, ValueError, KeyError, TypeError) as error:
        return {"status": status, "processing": None, "error": f"无法确认动态会话已完成：{error}"}


class TaskResultStore:
    def __init__(self, config, tasks, started_at):
        self.path = config.output_dir / "task_result.json"
        self.data = {
            "task_id": config.task_id, "config_path": str(config.config_path), "case_dir": str(config.case_dir),
            "output_dir": ".", "rounds": config.rounds,
            "model": config.model, "system_version": config.system_version,
            "started_at": started_at, "stopped_at": None, "duration_seconds": None,
            "status": "running", "summary": {},
            "tasks": [{"testbed": task.testbed_name, "main_serial": task.main_serial,
                       "model": task.model, "system_version": task.system_version,
                       "output_dir": task.output_dir.relative_to(config.output_dir).as_posix(),
                       "session_result": (task.output_dir / "session_result.json").relative_to(config.output_dir).as_posix(),
                       "status": "pending", "exit_code": None, "duration_seconds": None,
                       "processing": None} for task in tasks],
        }
        self.save()

    def save(self):
        tasks = self.data["tasks"]
        self.data["summary"] = {"total": len(tasks),
            "completed": sum(item["status"] == "completed" for item in tasks),
            "failed": sum(item["status"] == "failed" for item in tasks),
            "interrupted": sum(item["status"] == "interrupted" for item in tasks),
            "pending": sum(item["status"] in ("pending", "running") for item in tasks)}
        atomic_write_json(self.path, self.data)

    def update(self, serial, **values):
        item = next(item for item in self.data["tasks"] if item["main_serial"] == serial)
        item.update(values)
        self.save()

    def finish(self, *, interrupted=False) -> str:
        now = time.time()
        for item in self.data["tasks"]:
            if item["status"] in ("pending", "running"):
                item["status"] = "interrupted"
        states = {item["status"] for item in self.data["tasks"]}
        if interrupted or "interrupted" in states:
            status = "interrupted"
        elif "failed" in states:
            status = "failed"
        else:
            status = "completed"
        self.data.update(status=status, stopped_at=now,
                         duration_seconds=round(now - self.data["started_at"], 3))
        self.save()
        return status
