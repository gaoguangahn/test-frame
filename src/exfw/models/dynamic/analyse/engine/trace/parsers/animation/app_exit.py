"""
应用退出动效分析模块

功能说明:
- 测量应用退出过程的launcher动效卡顿和动效引擎卡顿
- 支持时间段多次应用退出场景分析

版本: v1.2.0
"""

from typing import Iterator, NamedTuple, SupportsInt, cast

import pandas as pd

from ...base.base_analyser import BaseTraceAnalyse
from ...base.constants import HonorMachines
from ...base.sqls import SqlFactory
from ...models.app_exit_data import (
    AppExitData,
    ExitAnimationResult,
)
from ..utils.frames import animator_fps, fill_transaction_frames, frame_intervals
from ..utils.util import is_all_none


class _UnlockEvent(NamedTuple):
    ts: int
    te: int
    name: str


class ExitAnimation(BaseTraceAnalyse):
    """获取应用退出动画卡顿的指标"""

    def __init__(self, context):
        super().__init__(context)
        self.sqls = SqlFactory.get_sql_class(self.device_brand)

    def analyse(self, start=None, end=None, **kwargs):
        """解析应用退出动画，统一的对外分析接口"""

        try:
            exits = self._analyse_internal(start, end)
        except Exception as e:
            return self.fail(f"应用退出动效分析失败: {e}")

        # 组装强类型返回结果
        results: list[ExitAnimationResult] = []
        for exit_slice in exits:
            results.append(
                ExitAnimationResult(
                    name=exit_slice.name,
                    op_start=start if start is not None else exit_slice.launching_time[0],
                    animator_time=round(
                        (exit_slice.animator_time[1] - exit_slice.animator_time[0])
                        / 1_000_000,
                        2,
                    ),
                    animator_fps=exit_slice.animator_fps,
                    animation_frames=exit_slice.animation_frames,
                    transaction_frames=exit_slice.transaction_frames,
                )
            )

        return self.success(results)

    def _analyse_internal(
        self,
        start_time: int | None = None,
        end_time: int | None = None,
    ) -> list[AppExitData]:
        """执行公共步骤，返回状态列表"""

        exits: list[AppExitData] = []

        # 解析/校验时间范围
        actual_start_time, actual_end_time = self._validate_time_range(
            start_time, end_time
        )
        if actual_start_time is None or actual_end_time is None:
            raise ValueError("获取trace检测时间段失败")

        # 1) 获取应用退出到桌面退出次数
        self._get_launching_desktop(
            exits, start_time=actual_start_time, end_time=actual_end_time
        )

        # 2) 获取锁屏解锁到桌面的次数
        if self.device_brand in HonorMachines.HONOR_BRANDS:
            self._get_unlock(exits, start_time=actual_start_time, end_time=actual_end_time)

        if len(exits) == 0:
            self.logger.d("没有识别到应用退出")
            return exits

        # 3) 获取动画起止时间戳
        self._get_animator_time(
            exits, start_time=actual_start_time, end_time=actual_end_time
        )

        # 4) 退出动画只保留有有效帧间隔的样本。
        self._get_launcher_view_frames(
            exits, start_time=actual_start_time, end_time=actual_end_time
        )
        exits = [item for item in exits if item.animation_frames]
        if exits and self.device_brand in HonorMachines.HONOR_BRANDS:
            fill_transaction_frames(
                self.tp, self.sqls, exits, actual_start_time, actual_end_time
            )
        return exits

    def _get_launching_desktop(
        self, exits: list[AppExitData], start_time: int, end_time: int
    ):
        """获取launching: launcher的事件"""
        try:
            self.table_handler.view_android_startups()
        except Exception as error:
            raise RuntimeError(f"构建启动分析表失败: {error}") from error

        sql = self.sqls.query_exit_desktop(start_time=start_time, end_time=end_time)
        df_exit = self.tp.query(sql)

        if df_exit.empty:
            return

        # 填充默认值
        df_exit = df_exit.fillna(
            {
                "package": "unknown",
                "ts": -1,
                "ts_end": -1,
                "dur": -1,
                "upid": -1,
                "pid": -1,
                "startup_type": "unknown",
            }
        )

        for _, row in df_exit.iterrows():
            pkg_name = cast(str, row["package"])
            upid = cast(int | float, row.get("upid", -1))
            if pd.isna(upid):
                upid = -1
            else:
                upid = int(upid)

            exits.append(
                AppExitData(
                    name=pkg_name,
                    upid=upid,
                    launching_time=cast(tuple[int, int], (row["ts"], row["ts_end"])),
                    type="launching",
                )
            )

    def _get_unlock(self, exits: list[AppExitData], start_time: int, end_time: int):
        """获取解锁到桌面的退出次数（仅荣耀设备支持）"""
        unlock_sql = self.sqls.query_unlock_animation_flag(
            start_time=start_time, end_time=end_time
        )
        unlock_data = self.tp.query(unlock_sql)
        if unlock_data.empty:
            return

        # 单独获取桌面的upid
        launcher_upid_sql = self.sqls.query_process_upid(
            process_name=self.sqls.launcher_process
        )
        upid_data = self.tp.query(launcher_upid_sql)
        launcher_upid = int(upid_data.iloc[0]["upid"]) if not upid_data.empty else -1

        pairs = []
        temp_begin = None
        for row in cast(Iterator[_UnlockEvent], unlock_data.itertuples(index=False)):
            name = str(row.name)
            if name.startswith("BeginFluencyDetect"):
                temp_begin = row
            elif name.startswith("EndFluencyDetect") and temp_begin:
                pairs.append((temp_begin, row))
                temp_begin = None  # 重置，等待下一个 begin

        for begin, end in pairs:
            exits.append(
                AppExitData(
                    name="unlock",
                    upid=launcher_upid,
                    launching_time=(int(begin.ts), int(end.te)),
                    type="unlock",
                )
            )

    def _get_animator_time(
        self, exits: list[AppExitData], start_time: int, end_time: int
    ):
        """获取动画器(Animator)的开始和结束时间戳"""
        if len(exits) == 0:
            return

        for i, exit_slice in enumerate(exits):
            if exit_slice.launching_time == (-1, -1):
                continue
            if exit_slice.type == "unlock":
                exit_slice.animator_time = exit_slice.launching_time
                continue

            # 1. 确定时间边界
            pre_launching_te = exits[i - 1].launching_time[1] if i > 0 else start_time
            next_exit_ts = (
                exits[i + 1].launching_time[0] if i < len(exits) - 1 else end_time
            )
            if next_exit_ts == -1:
                next_exit_ts = end_time

            animator_ts, animator_te = -1, -1

            # 2. 荣耀专属：FluencyDetect 打点
            if self.device_brand in HonorMachines.HONOR_BRANDS:
                try:
                    sql = self.sqls.query_exit_animation_flag(
                        pre_launching_te, next_exit_ts
                    )
                    df = self.tp.query(sql)
                    if not df.empty and not is_all_none(df):
                        ts, te = int(df["ts"].iloc[0]), int(df["te"].iloc[0])
                        if te - ts >= 100_000_000:
                            animator_ts, animator_te = ts, te
                except Exception as e:
                    self.logger.d(f"FluencyDetect 查询失败：{e}")

            # 3. 通用兜底与竞品逻辑
            if animator_ts == -1 or animator_te == -1:
                animator_ts, animator_te = self._get_exit_fallback_animator(
                    exit_slice.launching_time[0], exit_slice.launching_time[1]
                )

            # 4. 最终赋值
            exit_slice.animator_time = (animator_ts, animator_te)

    def _get_exit_fallback_animator(self, start_time: int, end_time: int):
        """退出场景的通用兜底与竞品 Animator 查询逻辑"""
        sql = self.sqls.query_animator(
            start_time,
            end_time,
            self.sqls.exit_animator_process,
            self.sqls.exit_animator_name,
        )
        df = self.tp.query(sql)

        if not df.empty:
            df = df[df["slice_dur"] > 100_000_000]

        if df.empty:
            return -1, -1

        if self.device_brand in ["Xiaomi", "Honor"]:
            return int(df.iloc[0]["slice_ts"]), int(df.iloc[0]["slice_te"])
        else:
            temp_ts, temp_te = (
                int(df.iloc[0]["slice_ts"]),
                int(df.iloc[0]["slice_te"]),
            )
            for _, row in df.iterrows():
                row_ts, row_te = (
                    int(cast(SupportsInt, row["slice_ts"])),
                    int(cast(SupportsInt, row["slice_te"])),
                )
                if row_ts > temp_te:
                    temp_ts, temp_te = row_ts, row_te
                elif row_ts > temp_ts and row_te > temp_te:
                    temp_te = row_te
            return temp_ts, temp_te

    def _get_launcher_view_frames(
        self, exits: list[AppExitData], start_time: int, end_time: int
    ):
        """获取launcher绘制的动画帧的信息"""
        launcher_upid = next((item.upid for item in exits if item.upid != -1), -1)
        animations = [item for item in exits if -1 not in item.animator_time]
        if launcher_upid == -1 or not animations:
            return

        self.table_handler.table_launcher_actual_timelines(
            launcher_upid, start_time, end_time
        )
        self.table_handler.table_sf_actual_timelines()

        for exit_slice in animations:
            animator_ts, animator_te = exit_slice.animator_time
            range_sql = self.sqls.query_range_timelines(
                start_time=animator_ts, end_time=animator_te
            )
            timelines = self.tp.query(range_sql)
            if timelines.empty:
                continue

            exit_slice.animation_frames = frame_intervals(timelines["sf_te"])
            if exit_slice.animation_frames:
                exit_slice.animator_fps = animator_fps(
                    self.tp, self.sqls, animator_ts, animator_te
                )
