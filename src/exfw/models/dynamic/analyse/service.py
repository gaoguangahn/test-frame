"""正常运行和历史补解析共用的入口。线程池由调用方创建和关闭。"""
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context

from .log_analysis import log_jobs, log_result, parse_log_file
from .profile import AnalysisProfile
from .trace_analysis import parse_trace_file, trace_jobs, trace_result

logger = logging.getLogger(__name__)


class AnalysisService:
    def __init__(self, executor: ThreadPoolExecutor, *, profile: AnalysisProfile):
        self._executor = executor
        self._profile = profile

    def parse(self, log_path, trace_path, brand, *, trace_scenes: dict[str, str] | None = None):
        """日志和 Trace 分批处理，单侧失败不影响另一侧。"""
        logs = self._run(log_jobs(log_path, self._profile.log), parse_log_file, log_result, brand)
        traces = self._run(
            trace_jobs(trace_path, self._profile.trace), parse_trace_file, trace_result, brand,
        )
        logs.sort(key=lambda row: row.get("log_file", ""))
        traces.sort(key=lambda row: (row.get("trace_file", ""), row.get("metric", "")))
        for row in traces:
            row["scene"] = row.get("scene") or (trace_scenes or {}).get(row.get("trace_name"), "")
        logger.info(
            "解析完成：日志 %d 项，Trace %d 项，含错误 %d 项",
            len(logs), len(traces), sum(bool(row.get("error")) for row in logs + traces),
        )
        return logs, traces

    def _run(self, jobs, parse_file, make_result, brand):
        """单项提交失败或执行失败时，仍然收集其他已提交任务。"""
        results = []
        pending = {}

        def failed(file, spec, exc):
            logger.exception("解析任务失败：%s，%s", file, spec)
            results.append(make_result(file, spec, error=str(exc)))

        try:
            for file, spec in jobs:
                try:
                    future = self._executor.submit(copy_context().run, parse_file, file, spec, brand)
                    pending[future] = (file, spec)
                except Exception as exc:
                    failed(file, spec, exc)
        except Exception as exc:
            logger.exception("枚举解析文件失败")
            results.append({"success": False, "error": str(exc)})

        for future in as_completed(pending):
            try:
                results.append(future.result())
            except Exception as exc:
                file, spec = pending[future]
                failed(file, spec, exc)
        return results
