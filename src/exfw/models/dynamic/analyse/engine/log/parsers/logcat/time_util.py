"""logcat 不带年份。用闰年内的秒数保存月日和时间，关联执行窗口时再确定年份。"""
from datetime import datetime, timedelta

_BASE = datetime(2000, 1, 1)
_FORMAT = "%m-%d %H:%M:%S.%f"


def parse_log_time(text: str) -> float | None:
    try:
        stamp = datetime.strptime(f"2000-{text}", f"%Y-{_FORMAT}")
    except ValueError:
        return None
    return (stamp - _BASE).total_seconds()


def format_log_time(seconds: float) -> str:
    return (_BASE + timedelta(seconds=seconds)).strftime(_FORMAT)[:-3]


def match_log_time(seconds: float, reference: float) -> float | None:
    """以采集时间为准，跨年时取离参考窗口最近的有效日期。"""
    stamp = _BASE + timedelta(seconds=seconds)
    year = datetime.fromtimestamp(reference).year
    candidates = []
    for y in (year, year - 1, year + 1):
        try:
            candidates.append(stamp.replace(year=y).timestamp())
        except ValueError:  # 非闰年没有 2 月 29 日
            continue
    return min(candidates, key=lambda ts: abs(ts - reference)) if candidates else None
