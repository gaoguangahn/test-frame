from pathlib import Path

from ..result import AnalyseResult
from . import parsers
from .base.context import TraceContext
from .models.app_exit_data import ExitAnimationResult
from .models.click_transition_data import ClickTransitionResult
from .models.control_center_data import ControlCenterResult
from .models.keyboard_popup_data import KeyboardPopupResult
from .models.multi_task_data import MultiTaskResult
from .models.start_transition_data import StartupTransitionResult
from .models.swipe_offscreen_data import SwipeOffScreenResult
from .models.swipe_onscreen_data import SwipeOnScreenResult


class TraceParser:
    """进入 with 时启动 Perfetto，退出时释放该 Trace 的处理进程。"""

    def __init__(
        self,
        trace_file: str,
        exe_path: str | None = None,
        device_brand: str = "Honor",
    ):
        """
        初始化 Trace 解析器
        :param trace_file: 必传，trace 文件的路径
        :param exe_path: 可选，trace_processor_shell_win.exe 的路径。不传则使用库内默认路径
        :param device_brand: 可选，设备品牌，默认为 "Honor"
        """

        if exe_path is None:
            exe_path = str(Path(__file__).resolve().parent / "res" / "trace_processor_shell_win.exe")
        self._exe_path = exe_path
        self._trace_file = trace_file
        self._device_brand = device_brand
        self.context: TraceContext | None = None

    def __enter__(self):
        if self.context is not None:
            raise RuntimeError("同一个 TraceParser 不能嵌套使用")
        self.context = TraceContext(self._exe_path, self._trace_file, self._device_brand)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        context = self.context
        self.context = None
        if context is not None:
            context.close()

    def _require_context(self) -> TraceContext:
        if self.context is None:
            raise RuntimeError(
                "TraceParser 尚未初始化，请使用 'with TraceParser(...) as parser:' 语法"
            )
        return self.context

    def startup_transition(
        self,
        from_app: str | None = None,
        start: int | None = None,
        end: int | None = None,
    ) -> AnalyseResult[list[StartupTransitionResult]]:
        """
        解析应用启动响应与动效指标
        :param from_app: 起始进程名（如 Launcher）
        :param start: 搜索起始时间戳 (ns)
        :param end: 搜索结束时间戳 (ns)
        """
        analyser = parsers.StartupTransition(self._require_context())
        return analyser.analyse(from_app=from_app, start=start, end=end)

    def non_desk_start(
        self,
        from_app: str | None = None,
        start: int | None = None,
        end: int | None = None,
    ) -> AnalyseResult[list[StartupTransitionResult]]:
        """
        解析非桌面启动响应与动效指标
        :param from_app: 非桌面启动必须指定起始进程名
        :param start: 搜索起始时间戳 (ns)
        :param end: 搜索结束时间戳 (ns)
        """
        analyser = parsers.NonDeskStart(self._require_context())
        return analyser.analyse(from_app=from_app, start=start, end=end)

    def exit_animation(
        self, start: int | None = None, end: int | None = None
    ) -> AnalyseResult[list[ExitAnimationResult]]:
        """
        解析应用退出动画指标
        :param start: 搜索起始时间戳 (ns)
        :param end: 搜索结束时间戳 (ns)
        """
        analyser = parsers.ExitAnimation(self._require_context())
        return analyser.analyse(start=start, end=end)

    def click_transition(
        self, start: int | None = None, end: int | None = None
    ) -> AnalyseResult[list[ClickTransitionResult]]:
        """
        解析应用内点击转场时间指标
        :param start: 搜索起始时间戳 (ns)
        :param end: 搜索结束时间戳 (ns)
        """
        analyser = parsers.ClickTransition(self._require_context())
        return analyser.analyse(start=start, end=end)

    def swipe_offscreen(
        self,
        package: str,
        activity: str,
        start: int | None = None,
        end: int | None = None,
    ) -> AnalyseResult[list[SwipeOffScreenResult]]:
        """
        解析应用内离手滑动动效卡顿指标
        :param package: 目标应用包名
        :param activity: 目标应用 Activity
        :param start: 搜索起始时间戳 (ns)
        :param end: 搜索结束时间戳 (ns)
        """
        analyser = parsers.SwipeOffScreen(self._require_context())
        return analyser.analyse(
            package=package, activity=activity, start=start, end=end
        )

    def swipe_onscreen(
        self,
        package: str,
        activity: str,
        start: int | None = None,
        end: int | None = None,
        vertical: bool = True,
    ) -> AnalyseResult[list[SwipeOnScreenResult]]:
        """
        解析应用内跟手滑动动效卡顿指标
        :param package: 目标应用包名
        :param activity: 目标应用 Activity
        :param start: 搜索起始时间戳 (ns)
        :param end: 搜索结束时间戳 (ns)
        :param vertical: 是否为垂直滑动 (默认 True)
        """
        analyser = parsers.SwipeOnScreen(self._require_context())
        return analyser.analyse(
            package=package, activity=activity, start=start, end=end, vertical=vertical
        )

    def control_center(
        self, start: int | None = None, end: int | None = None
    ) -> AnalyseResult[list[ControlCenterResult]]:
        """
        解析下拉控制中心和通知栏的动效卡顿指标
        :param start: 搜索起始时间戳 (ns)
        :param end: 搜索结束时间戳 (ns)
        """
        analyser = parsers.ControlCenter(self._require_context())
        return analyser.analyse(start=start, end=end)

    def multi_task(
        self, start: int | None = None, end: int | None = None
    ) -> AnalyseResult[list[MultiTaskResult]]:
        """
        解析进入多任务界面的动效卡顿指标
        :param start: 搜索起始时间戳 (ns)
        :param end: 搜索结束时间戳 (ns)
        """
        analyser = parsers.MultiTask(self._require_context())
        return analyser.analyse(start=start, end=end)

    def keyboard_popup(
        self,
        from_app: str | None = None,
        start: int | None = None,
        end: int | None = None,
    ) -> AnalyseResult[list[KeyboardPopupResult]]:
        """
        解析输入法弹出响应和动效丢帧指标
        :param from_app: 触发输入法弹出的应用进程名
        :param start: 搜索起始时间戳 (ns)
        :param end: 搜索结束时间戳 (ns)
        """
        analyser = parsers.KeyboardPopup(self._require_context())
        return analyser.analyse(from_app=from_app, start=start, end=end)

    @property
    def trace_length(self) -> float:
        """获取 Trace 总时长（秒）"""
        return self.context.trace_length if self.context else 0.0

    @property
    def trace_start(self) -> int:
        """获取 Trace 起始时间戳 (ns)"""
        return self.context.trace_start if self.context else 0

    @property
    def trace_end(self) -> int:
        """获取 Trace 结束时间戳 (ns)"""
        return self.context.trace_end if self.context else 0
