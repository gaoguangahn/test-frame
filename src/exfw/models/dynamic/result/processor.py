"""动态结果流水线：解析、持久化、可选上传；执行状态由通用 session store 保存。"""
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from threading import RLock
from uuid import uuid4
import logging

from exfw.models.dynamic.result.parsed_store import ParsedResultStore
from copy import deepcopy
import json

from exfw.models.dynamic.upload.service import ReportClient, new_task


class DynamicResultProcessor:
    def __init__(
        self, output_dir, session_store, max_workers=2, parse_max_workers=8,
        *, analysis_enabled=True, upload_enabled=False, local_run_id=None, task_name=None, finish_task=False, result_dir=None,
    ):
        self._result_dir = result_dir or str(
            (output_dir.parent if session_store.data.testbed else output_dir).resolve()
        )
        self._analysis_enabled = analysis_enabled
        self._logger = logging.getLogger("exfw.dynamic.result")
        self.local_run_id = local_run_id or uuid4().hex
        self._finish_task = finish_task
        self.task_name = task_name
        self._session = session_store
        self._states = {}
        self._lock = RLock()
        self._closed = False
        self._upload_enabled = upload_enabled
        self._contexts = {}
        self._final = {}
        self._ready = {}
        self._queued = set()
        self._sender = None
        self._client = None
        self._parsed = self._executor = self._parse_executor = self._analysis = None
        if not analysis_enabled:
            return

        from exfw.models.dynamic.analyse.service import AnalysisService
        self._parsed = ParsedResultStore(output_dir, self.local_run_id)
        self._executor = ThreadPoolExecutor(max_workers=max(1, max_workers), thread_name_prefix="case-result-reporter")
        try:
            self._parse_executor = ThreadPoolExecutor(max_workers=max(1, parse_max_workers), thread_name_prefix="artifact-parser")
            self._analysis = AnalysisService(self._parse_executor)
        except Exception:
            self.shutdown()
            raise

    def _update(self, context, changes):
        key = (context["round"], context.get("case_id") or "__round_logs__")
        with self._lock:
            if context.get("case") == "__round_logs__":
                self._session.update_round_extension(context["round"], "dynamic_model", changes)
            else:
                self._session.update_case_extension(context["round"], context["case_id"], context["nodeid"], "dynamic_model", changes)
            if self._upload_enabled:
                self._contexts[key] = context
            state = self._states.setdefault(key, {})
            for phase in ("capture", "analysis", "upload"):
                if phase in changes:
                    state[phase] = changes[phase]

    def submit_case_result(self, task_context, *, log_path, trace_path, brand="Honor", capture_status=None, trace_scenes=None):
        if self._closed:
            raise RuntimeError("动态结果处理器已关闭")
        context = dict(task_context)
        self._update(context, {"capture": capture_status or {"status": "unknown"},
                               "analysis": {"status": "pending" if self._executor else "disabled"},
                               "upload": {"status": "pending" if self._upload_enabled else "disabled"}})
        if self._executor is None:
            self._publish(context, [], [])
            return None
        return self._executor.submit(copy_context().run, self._process, context, log_path, trace_path, brand, dict(trace_scenes or {}))

    def _process(self, context, log_path, trace_path, brand, trace_scenes=None):
        try:
            log_results, trace_results = self._analysis.parse(log_path, trace_path, brand)
            # 本地 Excel 继续使用原来的解析格式，文件清单在上传时单独提取。
            for trace in trace_results:
                name = trace.get("trace_name")
                trace["scene"] = trace.get("scene") or (trace_scenes or {}).get(name, "")
            self._parsed.update(context, log_results, trace_results)
            results = log_results + trace_results
            failed = sum(1 for result in results if result.get("success") is False or result.get("error"))
            succeeded = sum(1 for result in results if result.get("success") is True)
            status = "skipped" if not results else ("completed" if not failed else ("partial" if succeeded else "failed"))
            self._update(context, {"analysis": {"status": status, "failed": failed}})
        except Exception as error:
            self._logger.exception("解析结果保存失败：case=%s", context.get("case"))
            self._update(context, {"analysis": {"status": "failed", "error": str(error)}})
            log_results, trace_results = [], []
        self._publish(context, log_results, trace_results)

    def _publish(self, context, logs, traces):
        """解析关闭、解析失败和解析成功都能释放上传等待，轮次无需等待 teardown。"""
        if not self._upload_enabled:
            return
        key = (context["round"], context.get("case_id") or "__round_logs__")
        with self._lock:
            self._ready[key] = (logs, traces)
            self._enqueue(key)

    def start_upload(self, task_id):
        """主设备信息已写入本次运行目录，后台注册，不阻塞首个用例。"""
        if not self._upload_enabled or self._sender:
            return
        self._sender = ThreadPoolExecutor(max_workers=1, thread_name_prefix="report-upload")
        self._sender.submit(self._register, task_id)
        with self._lock:
            for key in list(self._ready):
                self._enqueue(key)

    def _register(self, task_id):
        try:
            self._client = ReportClient()
            self._connect(task_id)
        except Exception:
            self._logger.exception("报告注册失败，设备结束时重试")

    def _connect(self, task_id):
        info = json.loads((self._session.path.parent / "main_device_info.json").read_text(encoding="utf-8"))
        model = info.get("model") or info["detail"].get("model")
        name = self.task_name or info["detail"].get("system_version") or task_id
        task = new_task(model, name, self._session.data.started_at, task_id, result_dir=self._result_dir)
        self._client.register(task, info, testbed=self._session.data.testbed,
                              analysis_enabled=self._analysis_enabled)

    def case_finished(self, number, case_id):
        """仅 teardown 最终落盘后调用。快照与解析完成的先后顺序不固定。"""
        if not self._upload_enabled:
            return
        key = (number, case_id)
        with self._lock:
            case = next((c for r in self._session.data.rounds if r.round == number
                         for c in r.cases if c.case_id == case_id), None)
            if case is None or case.outcome == "pending" or key in self._queued:
                return
            # setup 提前失败时可能根本没进入采集 fixture，执行结果仍应上传。
            if key not in self._states:
                context = dict(round=number, case_id=case_id, nodeid=case.nodeid, case=case.case_name)
                self._update(context, {"capture": {"status": "not_run"},
                                       "analysis": {"status": "not_run" if self._analysis_enabled else "disabled"},
                                       "upload": {"status": "pending"}})
                self._ready[key] = ([], [])
            self._final[key] = deepcopy(case)
            self._enqueue(key)

    def _enqueue(self, key):
        # 两个完成信号在同一把锁下汇合，网络请求只由独立线程执行。
        if not self._sender or key in self._queued or key not in self._ready:
            return
        if key[1] != "__round_logs__" and key not in self._final:
            return
        self._queued.add(key)
        self._sender.submit(self._send, key, self._final.pop(key, None), *self._ready.pop(key))

    def _mark(self, number, key):
        context = self._contexts.get((number, key))
        if context:
            self._update(context, {"upload": {"status": "completed"}})

    def _send(self, key, case, logs, traces):
        if not self._client or not self._client.base:
            return
        try:
            # 最终执行快照可能早于解析完成，解析状态从已汇合的状态表获取。
            self._client.send(key[0], case, logs, traces, self._mark, self._states[key])
        except Exception:
            self._logger.exception("增量上传失败，设备结束时补传 %s", key)

    def upload_session(self, task_id):
        """队列排空后核对遗漏，最后提交设备汇总。"""
        try:
            session = self._session.data
            if not self._client:
                self._client = ReportClient()
            if not self._client.base:
                self._connect(task_id)
            status = self._client.finish_device(session, self._parsed.data if self._parsed else None, self._mark)
            result = dict(status=status, task_id=task_id)
            if self._finish_task:
                result["report_id"] = self._client.finish(task_id, status, session.stopped_at)
            return result
        except Exception as error:
            self._logger.exception("报告上传失败，本地结果已保留")
            for key, state in self._states.items():
                if state.get("upload", {}).get("status") == "pending":
                    self._update(self._contexts[key], {"upload": {"status": "failed", "error": str(error)}})
            return dict(status="failed", task_id=task_id, error=str(error))

        finally:
            if self._client:
                self._client.close()

    def record_capture_failure(self, task_context, error):
        self._update(dict(task_context), {"capture": {"status": "failed", "error": str(error)},
                    "analysis": {"status": "not_run" if self._executor else "disabled"},
                    "upload": {"status": "pending" if self._upload_enabled else "disabled"}})
        self._publish(task_context, [], [])

    def summary(self):
        with self._lock:
            result = {"total": len(self._states), "capture": {}, "analysis": {}, "upload": {}}
            for state in self._states.values():
                for phase in ("capture", "analysis", "upload"):
                    status = state.get(phase, {}).get("status", "pending")
                    result[phase][status] = result[phase].get(status, 0) + 1
            return result

    def shutdown(self, wait=True):
        if self._closed:
            return
        self._closed = True
        if self._executor is not None:
            self._executor.shutdown(wait=wait)
        if self._parse_executor is not None:
            self._parse_executor.shutdown(wait=wait)
        if self._sender is not None:
            self._sender.shutdown(wait=wait)
