from typing import Any

from ...result import AnalyseResult
from ...utils.logger import ParseLogger
from .context import TraceContext


class BaseTraceAnalyse:
    """同一份 Trace 的分析器共享处理进程、临时表和时间范围。"""

    def __init__(self, context: TraceContext):
        self.context = context
        self.tp = context.tp
        self.table_handler = context.table_handler
        self.device_brand = context.device_brand
        self.logger = ParseLogger(self.__class__.__name__)

    def success[T](self, data: T) -> AnalyseResult[T]:
        return AnalyseResult(success=True, data=data)

    def fail(self, error: object) -> AnalyseResult[Any]:
        return AnalyseResult(success=False, error=str(error))

    def _validate_time_range(self, start_ts: int | None, end_ts: int | None):
        """统一时间范围校验逻辑"""
        if start_ts is None or end_ts is None:
            trace_start = self.context.trace_start
            trace_end = self.context.trace_end

            if trace_start == -1 or trace_end == -1:
                return None, None

            start_ts = trace_start if start_ts is None else start_ts
            end_ts = trace_end if end_ts is None else end_ts

        return start_ts, end_ts
