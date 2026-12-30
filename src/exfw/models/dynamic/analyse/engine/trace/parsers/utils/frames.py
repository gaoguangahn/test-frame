"""启动与退出动画共用的帧间隔、帧率与动效引擎采样。"""

import numpy as np
import pandas as pd

from ....utils.logger import ParseLogger

logger = ParseLogger("AnimationFrames")


def frame_intervals(end_ts: pd.Series) -> list[float]:
    """相邻帧结束时间之差，按毫秒返回，排除重复帧。"""
    intervals = end_ts.astype(float).diff() / 1_000_000
    return intervals[intervals > 0].round(2).tolist()


def animator_fps(tp, sqls, start_time: int, end_time: int) -> int | None:
    """按 VSYNC-sf 正间隔统计主频段，样本数相同时仍优先高帧率。"""
    try:
        vsync = tp.query(sqls.query_vsync_sf(start_time, end_time))
        if len(vsync) < 2:
            return None
        durations = np.diff(vsync["ts"].to_numpy(dtype="int64")) / 1e6
        durations = durations[durations > 0]
        if not durations.size:
            return None
        counts, _ = np.histogram(1000 / durations, [0, 44, 70, 100, 130, 150, 175, np.inf])
        return (185, 165, 144, 120, 90, 60, 30)[np.argmax(counts[::-1])]
    except Exception as exc:
        logger.w(f"动画帧率获取失败 {start_time}~{end_time}: {exc}")
        return None


def fill_transaction_frames(tp, sqls, animations, start_time: int, end_time: int):
    """辅助动效查询失败时，保留已算出的响应时间和桌面帧间隔。"""
    try:
        data = tp.query(sqls.quick_transaction(start_time=start_time, end_time=end_time))
        if data.empty:
            return
        data = data[["apply_ts", "apply_te"]].astype(float)
        for animation in animations:
            start, end = animation.animator_time
            mask = (data["apply_ts"] >= start) & (data["apply_te"] <= end)
            animation.transaction_frames = frame_intervals(data.loc[mask, "apply_te"])
    except Exception as exc:
        logger.w(f"动效引擎帧间隔获取失败 {start_time}~{end_time}: {exc}")
