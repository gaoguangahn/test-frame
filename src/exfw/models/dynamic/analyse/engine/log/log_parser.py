from ..result import AnalyseResult
from . import parsers
from .base import BaseLogAnalyse
from .base.context import LogContext


class LogParser:
    """同一文件的多个指标共用一个日志上下文。"""

    def __init__(self, file_path: str, device_brand: str = "Honor"):
        self.file_path = file_path
        self.device_brand = device_brand
        self.context: LogContext | None = None

    def __enter__(self):
        self.context = LogContext(self.file_path, self.device_brand)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.context = None

    def _run_analyser(self, analyser: type[BaseLogAnalyse], **kwargs) -> AnalyseResult:
        if self.context is None:
            raise RuntimeError(
                "LogParser 尚未初始化，请使用 'with LogParser(...) as parser:'"
            )

        try:
            return analyser(self.context).analyse(**kwargs)
        except Exception as e:
            return AnalyseResult(success=False, error=str(e))

    def parse_io_measure(self, **kwargs) -> AnalyseResult:
        """解析 IO Measure 日志"""
        return self._run_analyser(parsers.IOMeasureAnalyser, **kwargs)

    def parse_io_stat(self, **kwargs) -> AnalyseResult:
        """解析 IO Stat 采样数据"""
        return self._run_analyser(parsers.IOStatAnalyser, **kwargs)

    def parse_adb_log(self, **kwargs) -> AnalyseResult:
        """解析 ADB iAware 日志"""
        return self._run_analyser(parsers.AdbLogAnalyser, **kwargs)

    def parse_jank_log(self, **kwargs) -> AnalyseResult:
        """解析 Jank 卡顿日志"""
        return self._run_analyser(parsers.JankLogAnalyser, **kwargs)

    def parse_events_log(self, **kwargs) -> AnalyseResult:
        """解析 Event Log Activity 启动耗时"""
        return self._run_analyser(parsers.EventsLogAnalyser, **kwargs)

    def parse_dumpsys_meminfo(self, **kwargs) -> AnalyseResult:
        """解析 dumpsys meminfo 输出，提取 Free RAM、DMA-BUF、GPU、Used RAM、ZRAM 等内存指标"""
        return self._run_analyser(parsers.DumpsysMemoryAnalyser, **kwargs)

    def parse_proc_memory(self, **kwargs) -> AnalyseResult:
        """解析 /proc/meminfo, /proc/vmstat 等系统内存指标"""
        return self._run_analyser(parsers.ProcMemoryAnalyser, **kwargs)

    def parse_animation_jank(self, **kwargs) -> AnalyseResult:
        """解析性能雷达：动画卡顿 (ANIMATION_JANK_FRAME)"""
        return self._run_analyser(parsers.AnimationJankAnalyser, **kwargs)

    def parse_fling_jank(self, **kwargs) -> AnalyseResult:
        """解析性能雷达：滑动卡顿 (FLING_JANK_FRAME)"""
        return self._run_analyser(parsers.FlingJankAnalyser, **kwargs)

    def parse_fluency_fling_jank(self, **kwargs) -> AnalyseResult:
        """解析性能雷达：流畅度滑动卡顿 (FLUENCY_FLING_JANK_FRAME)"""
        return self._run_analyser(parsers.FluencyFlingJankAnalyser, **kwargs)
