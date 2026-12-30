from abc import ABC, abstractmethod
from typing import Any

from ...result import AnalyseResult
from ...utils.logger import ParseLogger
from .context import LogContext


class BaseLogAnalyse(ABC):
    """
    日志分析器抽象基类
    """

    def __init__(self, context: LogContext):
        self.context = context
        self.logger = ParseLogger(self.__class__.__name__)

    @abstractmethod
    def analyse(self, **kwargs) -> AnalyseResult:
        """所有 analyser 必须实现"""

    def success[T](self, data: T) -> AnalyseResult[T]:
        return AnalyseResult(success=True, data=data)

    def fail(self, error: object) -> AnalyseResult[Any]:
        return AnalyseResult(success=False, error=str(error))
