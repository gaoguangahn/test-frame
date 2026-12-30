"""
非桌面应用启动响应/应用启动动效分析模块

功能说明:
- 测量非桌面场景（如相机启动相册、微信启动小程序）的启动响应和动效
- 继承自 StartupTransition，复用底层 Trace 解析逻辑

版本: v1.1.0
"""

from ...models.start_transition_data import StartupAnalyseState
from .transition import StartupTransition


class NonDeskStart(StartupTransition):
    """非桌面应用启动响应/应用启动动效分析模块"""

    def _analyse_internal(
        self, from_app: str | None, start: int | None, end: int | None
    ) -> list[StartupAnalyseState]:
        """重写内部解析流程，按需裁剪不需要的步骤"""

        if not from_app:
            raise ValueError("缺少 from_app 参数，非桌面启动必须指定起始进程")

        # 1. 获取实际的分析时间范围
        actual_start_time, actual_end_time = self._validate_time_range(start, end)
        if actual_start_time is None or actual_end_time is None:
            raise ValueError("获取trace检测时间段失败")

        # 2. 获取 from_app 的 upid
        from_upid_sql = self.sqls.query_process_upid(process_name=from_app)
        from_upid_data = self.tp.query(from_upid_sql)
        from_app_upid = (
            int(from_upid_data.iloc[0]["upid"]) if not from_upid_data.empty else -1
        )
        if from_app_upid == -1:
            raise ValueError(f"获取 {from_app} upid失败")

        # 3. 与桌面启动共用查询，结果已经包含启动类型
        startup_states = self._get_launching_pkgs(actual_start_time, actual_end_time)
        if not startup_states:
            return startup_states

        # 4. 获取触控时间戳
        startup_states = self._get_deliver_input(
            startup_states, from_app, actual_start_time, actual_end_time
        )

        # 5. 获取动画起止时间戳
        self._get_animator_time(startup_states, actual_end_time)

        # 6. 输入事件的修正
        startup_states = self._correct_iq_input(startup_states)

        # 7. 获取起始应用的帧间隔 (复用 launcher_view_frames 逻辑)
        self._get_launcher_view_frames(
            startup_states, from_app_upid, actual_start_time, actual_end_time
        )

        # 8. 获取启动耗时 (内部会调用 _get_thread_states)
        self._get_startup_spend(startup_states)

        return startup_states
