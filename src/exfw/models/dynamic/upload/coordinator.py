"""解析完成和用例 teardown 都到齐后，在单独的上传线程提交结果。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import logging
from threading import Lock
from typing import TYPE_CHECKING

from .service import ReportClient, new_task

if TYPE_CHECKING:
    from exfw.pytest_framework.result.models import CaseResult

logger = logging.getLogger("exfw.dynamic.upload")


@dataclass
class _Submission:
    case: CaseResult | None = None
    context: dict | None = None
    payload: tuple[list, list, dict] | None = None
    queued: bool = False


class UploadCoordinator:
    def __init__(self, session, update, *, server_url: str, task_name, result_dir, analysis_enabled, finish_task):
        self._server_url = server_url
        self._session = session
        self._update = update
        self._task_name = task_name
        self._result_dir = result_dir
        self._analysis_enabled = analysis_enabled
        self._finish_task = finish_task
        self._lock = Lock()
        self._jobs: dict[tuple[int, str], _Submission] = {}
        self._sender: ThreadPoolExecutor | None = None
        self._client: ReportClient | None = None

    def start(self, task_id):
        with self._lock:
            if self._sender is not None:
                return
            try:
                self._sender = ThreadPoolExecutor(max_workers=1, thread_name_prefix="report-upload")
                self._sender.submit(self._register, task_id)
            except Exception:
                logger.exception("无法启动增量上传，设备结束时补传")
                return
            for key, job in self._jobs.items():
                self._enqueue(key, job)

    def _register(self, task_id):
        try:
            self._connect(task_id)
        except Exception:
            logger.exception("报告注册失败，设备结束时重试")

    def _connect(self, task_id) -> ReportClient:
        if self._client is None:
            enabled = self._session.data.extensions["dynamic_model"].get("capture_enabled", True)
            self._client = ReportClient(self._server_url, capture_enabled=enabled)
        if not self._client.base:
            info = json.loads((self._session.path.parent / "main_device_info.json").read_text(encoding="utf-8"))
            model = info.get("model") or info["detail"].get("model")
            name = self._task_name or info["detail"].get("system_version") or task_id
            task = new_task(model, name, self._session.data.started_at, task_id, result_dir=self._result_dir)
            self._client.register(task, info, testbed=self._session.data.testbed,
                                  analysis_enabled=self._analysis_enabled)
        return self._client

    def ready(self, key, context, logs, traces, state):
        """解析关闭、失败和成功都会到这里。轮级日志无须等待用例 teardown。"""
        with self._lock:
            job = self._jobs.setdefault(key, _Submission())
            if not job.queued:
                job.context = context
                job.payload = logs, traces, state
                self._enqueue(key, job)

    def case_finished(self, number, case: CaseResult):
        key = (number, case.case_id)
        with self._lock:
            job = self._jobs.setdefault(key, _Submission())
            if not job.queued:
                job.case = case
                self._enqueue(key, job)

    def _enqueue(self, key, job: _Submission):
        if self._sender is None or job.payload is None:
            return
        if key[1] != "__round_logs__" and job.case is None:
            return
        try:
            self._sender.submit(self._send, key, job.case, *job.payload)
        except Exception:
            logger.exception("上传任务提交失败，设备结束时补传 %s", key)
        job.queued = True
        # 后续补传使用持久化的 session 和 parsed 结果。
        job.case = job.payload = None

    def _mark(self, number, case_id):
        with self._lock:
            job = self._jobs.get((number, case_id))
        if job is not None and job.context is not None:
            self._update(job.context, {"upload": {"status": "completed"}})
            job.context = None

    def _send(self, key, case, logs, traces, state):
        if self._client is None or not self._client.base:
            return
        try:
            self._client.send(key[0], case, logs, traces, self._mark, state)
        except Exception:
            logger.exception("增量上传失败，设备结束时补传 %s", key)

    def shutdown(self, wait=True):
        if self._sender is not None:
            self._sender.shutdown(wait=wait)

    def finish(self, task_id, parsed):
        """排空队列后补传未确认的结果，最后提交设备汇总。"""
        try:
            session = self._session.data
            client = self._connect(task_id)
            status = client.finish_device(session, parsed, self._mark)
            result = dict(status=status, task_id=task_id)
            if self._finish_task:
                result["report_id"] = client.finish(task_id, status, session.stopped_at)
            return result
        except Exception as error:
            logger.exception("报告上传失败，本地结果已保留")
            for job in self._jobs.values():
                if job.context is not None:
                    self._update(job.context, {"upload": {"status": "failed", "error": str(error)}})
            return dict(status="failed", task_id=task_id, error=str(error))
        finally:
            self.close()

    def close(self):
        if self._client is not None:
            self._client.close()
            self._client = None
