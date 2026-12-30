from pathlib import Path

import pandas as pd
from perfetto.trace_processor import TraceProcessor, TraceProcessorConfig


class TraceProcessorHandler:
    """将 Perfetto 查询结果统一转换为 DataFrame。"""

    def __init__(self, binary: str, trace_file: str):
        if not Path(binary).is_file():
            raise FileNotFoundError(f"trace_processor_shell.exe not found: {binary}")
        if not Path(trace_file).is_file():
            raise FileNotFoundError(f"trace 文件不存在：{trace_file}")

        self.trace_processor = TraceProcessor(
            trace=trace_file, config=TraceProcessorConfig(bin_path=binary)
        )

    def query(self, sql: str) -> pd.DataFrame:
        return self.trace_processor.query(sql).as_pandas_dataframe()

    def get_trace_bounds(self) -> tuple[int, int]:
        """
        查询 trace 的起始和终止时间；无记录返回 (-1, -1)，SQL 异常向上传递。
        """
        df = self.query("select start_ts, end_ts from trace_bounds")
        if df.empty:
            return -1, -1

        start_ts = (
            int(df["start_ts"].iloc[0]) if df["start_ts"].iloc[0] is not None else 0
        )
        end_ts = (
            int(df["end_ts"].iloc[0]) if df["end_ts"].iloc[0] is not None else 0
        )
        return start_ts, end_ts

    def close(self):
        # Perfetto 负责关闭连接和回收它启动的进程。
        self.trace_processor.close()
