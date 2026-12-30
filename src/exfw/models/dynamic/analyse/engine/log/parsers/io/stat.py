"""
IOStat 日志分析模块

功能：解析 /sys/block/*/stat 采样数据，提取读写扇区数、IO 延迟等基础指标。
"""

from ...base.base_analyser import BaseLogAnalyse

IOSTAT_KEYS = [
    "Read-cnt",
    "Rmerge-cnt",
    "R-sectors",
    "Read-ms",
    "Write-cnt",
    "Wmerge-cnt",
    "W-sectors",
    "Write-ms",
    "inflat-IO",
    "IO-time",
    "IO-weighted-ms",
    "Discard-cnt",
    "discard-merge-cnt",
    "discard-sectors",
    "discard-ms",
    "flush-cnt",
    "flush-ms",
]


class IOStatAnalyser(BaseLogAnalyse):
    """解析 /sys/block/*/stat 采样数据，提取读写扇区数、IO 延迟等基础指标。"""

    def analyse(self, **kwargs):
        values = next(self.context.iter_lines(), "").split()
        if not values:
            return self.success({})
        if len(values) != len(IOSTAT_KEYS):
            return self.fail(f"IOStat 字段数量异常: 期望 {len(IOSTAT_KEYS)}, 实际 {len(values)}")

        # 原始计数保持字符串。无时间戳的快照仍可展示，但不能推算起止差值。
        result: dict[str, str | int | None] = {
            key: value if value.isdecimal() else None
            for key, value in zip(IOSTAT_KEYS, values)
        }
        _, separator, suffix = self.context.stem.rpartition("_")
        result["Timestamp"] = int(suffix) if separator and suffix.isdecimal() else None
        return self.success(result)
