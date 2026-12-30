"""动态结果流水线：解析、持久化、可选上传；执行状态由通用 session store 保存。"""
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import json
import logging
from functools import partial
from itertools import chain
from uuid import uuid4

from ..analyse.profile import AnalysisProfile
from .models import analysis_status, capture_files, empty_capture
from .parsed_store import ParsedResultStore


def _key(context):
    return context["round"], context.get("case_id") or "__round_logs__"


def _write_with_retry(write, *args, **kwargs):
    """仅对可安全重复的本地快照写入重试一次。"""
    try:
        write(*args, **kwargs)
    except OSError:
        logging.getLogger("exfw.dynamic.result").warning("本地结果写入失败，重试一次", exc_info=True)
        write(*args, **kwargs)


class DynamicResultProcessor:
    def __init__(
        self, output_dir, session_store, max_workers=2, parse_max_workers=8,
        *, analysis_profile: AnalysisProfile | None, upload_url: str | None = None,
        local_run_id=None, task_name=None, finish_task=False, result_dir=None,
    ):
        self._logger = logging.getLogger("exfw.dynamic.result")
        self.local_run_id = local_run_id or uuid4().hex
        self.task_name = task_name
        self._session = session_store
        self._closed = False
        self._upload = None
        if upload_url is not None:
            from ..upload.coordinator import UploadCoordinator

            self._upload = UploadCoordinator(
                session_store, partial(self._update, flush=True), server_url=upload_url,
                task_name=task_name, finish_task=finish_task,
                result_dir=result_dir or str((output_dir.parent if session_store.data.testbed else output_dir).resolve()),
                analysis_enabled=analysis_profile is not None,
            )
        self._parsed = self._executor = self._parse_executor = self._analysis = None
        if analysis_profile is None:
            return

        from exfw.models.dynamic.analyse.service import AnalysisService
        self._parsed = ParsedResultStore(output_dir, self.local_run_id)
        self._executor = ThreadPoolExecutor(max_workers=max(1, max_workers), thread_name_prefix="case-result-reporter")
        try:
            self._parse_executor = ThreadPoolExecutor(max_workers=max(1, parse_max_workers), thread_name_prefix="artifact-parser")
            self._analysis = AnalysisService(self._parse_executor, profile=analysis_profile)
        except Exception:
            self.shutdown()
            raise

    def _update(self, context, changes, *, flush=False):
        number = context["round"]
        if context.get("case") == "__round_logs__":
            self._session.update_round_extension(number, "dynamic_model", changes, flush=flush)
        else:
            self._session.update_case_extension(
                number, context["case_id"], context["nodeid"], "dynamic_model", changes, flush=flush,
            )

    def _capture_data(self, context, capture, *, analyze=True):
        data = {k: context[k] for k in ("action_stats", "failure_scene") if k in context}
        analysis = "pending" if analyze else "not_run"
        return {
            **data, "capture": capture,
            "analysis": {"status": analysis if self._executor else "disabled"},
            "upload": {"status": "pending" if self._upload is not None else "disabled"},
        }

    def save_capture(self, task_context, capture) -> bool:
        """清单落盘成功后，调用方才能确认 Trace 并提交解析。"""
        if self._closed:
            raise RuntimeError("动态结果处理器已关闭")
        try:
            _write_with_retry(self._update, task_context, self._capture_data(task_context, capture), flush=True)
        except (OSError, TypeError, ValueError) as error:
            if not isinstance(error, OSError):
                # 仅在写入失败时核对清单，不能把会话冲突等程序错误当成坏清单。
                try:
                    json.dumps(capture, ensure_ascii=False).encode("utf-8")
                except (TypeError, ValueError):
                    capture = empty_capture()
                else:
                    raise
            self._logger.error("采集清单保存失败，跳过解析：case=%s error=%s", task_context.get("case"), error)
            self.record_capture_failure(task_context, "save", error, capture)
            return False
        return True

    def submit_case_result(self, task_context, capture=None):
        """轮次直接提交。停采时只暂存执行信息，随 pytest 最终结果落盘。"""
        if capture is None:
            self._record_unprocessed(task_context, empty_capture())
        elif self.save_capture(task_context, capture):
            return self.process_artifacts(task_context, capture)

    def process_artifacts(self, task_context, capture):
        context = dict(task_context)
        if self._executor is None:
            self._publish(context, [], [])
            return None
        try:
            return self._executor.submit(copy_context().run, self._process, context, capture)
        except Exception as error:
            self._analysis_failed(context, "submit", error)
            return None

    def _analysis_failed(self, context, stage, error, logs=None, traces=None):
        self._logger.exception("解析流程失败：case=%s stage=%s", context.get("case"), stage)
        self._update(context, {"analysis": {"status": "failed", "stage": stage, "error": str(error)}})
        self._publish(context, logs or [], traces or [])

    def _process(self, context, capture):
        try:
            if self._analysis is None or self._parsed is None:
                raise RuntimeError("解析服务未初始化")
            log_files, trace_files, scenes = capture_files(self._session.path.parent, capture)
            logs, traces = self._analysis.parse(log_files, trace_files, "Honor", trace_scenes=scenes)
            analysis = analysis_status(logs, traces)
        except Exception as error:
            self._analysis_failed(context, "parse", error)
            return

        try:
            _write_with_retry(self._parsed.update, context, logs, traces)
        except Exception as error:
            self._analysis_failed(context, "save", error, logs, traces)
            return

        # 明细已经独立落盘。会话状态随下一次用例、轮次或会话提交一起保存。
        try:
            self._update(context, {"analysis": analysis})
        except Exception:
            self._logger.exception("已保存解析明细，更新会话状态失败：case=%s", context.get("case"))
        self._publish(context, logs, traces)

    def _publish(self, context, logs, traces):
        if self._upload is None:
            return
        number, case_id = _key(context)
        if case_id == "__round_logs__":
            extensions = self._session.data.round_extensions[number]
        else:
            extensions = self._session.get_case(number, case_id).extensions
        self._upload.ready((number, case_id), context, logs, traces, extensions["dynamic_model"])

    def start_upload(self, task_id):
        if self._upload is not None:
            self._upload.start(task_id)

    def case_finished(self, number, case_id):
        """setup 提前失败时补空清单，防止离线重解析拾取目录里的旧文件。"""
        case = self._session.get_case(number, case_id)
        if case is None or case.outcome == "pending":
            return
        if "capture" not in case.extensions.get("dynamic_model", {}):
            context = dict(round=number, case_id=case_id, nodeid=case.nodeid, case=case.case_name)
            self._record_unprocessed(context, empty_capture())
        if self._upload is not None:
            self._upload.case_finished(number, case)

    def upload_session(self, task_id):
        if self._upload is None:
            return None
        return self._upload.finish(task_id, self._parsed.data if self._parsed else None)

    def _record_unprocessed(self, context, capture):
        self._update(context, self._capture_data(context, capture, analyze=False))
        self._publish(context, [], [])

    def record_capture_failure(self, task_context, stage, error, capture=None):
        manifest = capture if capture is not None else empty_capture()
        issue = {"name": "capture", "stage": stage, "error": str(error)}
        self._record_unprocessed(task_context, {**manifest, "errors": [*manifest["errors"], issue]})

    def summary(self):
        """从同一版会话快照取数，统计口径仍包含每轮日志处理任务。"""
        data = self._session.data
        result = {"total": 0, "capture_errors": 0, "analysis": {}, "upload": {}}
        for extensions in chain((case.extensions for case in data.cases), data.round_extensions.values()):
            state = extensions.get("dynamic_model", {})
            if "capture" not in state:
                continue
            result["total"] += 1
            result["capture_errors"] += len(state["capture"]["errors"])
            for phase in ("analysis", "upload"):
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
        if self._upload is not None:
            self._upload.shutdown(wait=wait)

    def close(self):
        """会话保存失败时也要释放已建立的上传连接。"""
        self.shutdown()
        if self._upload is not None:
            self._upload.close()
