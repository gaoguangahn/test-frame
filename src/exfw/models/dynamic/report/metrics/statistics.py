"""报告通用统计。值的有效性和分组范围由对应指标确定。"""
import numpy as np


def safe_int(value):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def avg_and_std(values):
    """第 0 页沿用总体标准差。"""
    if not values:
        return "-", "-"
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    return round(mean, 2), round(variance**0.5, 2)


def describe(values):
    """Trace 分组页沿用样本标准差和原有行序，单样本的标准差记为 0。"""
    if not len(values):
        return dict.fromkeys(("Count", "Avg", "Std", "Min", "Max", "25%", "50%", "75%"), "-")
    data = np.asarray(values)
    q1, median, q3 = np.percentile(data, (25, 50, 75))
    return {
        "Count": len(data),
        "Avg": round(np.mean(data), 2),
        "Std": round(np.std(data, ddof=1), 2) if len(data) > 1 else 0.0,
        "Min": round(np.min(data), 2),
        "Max": round(np.max(data), 2),
        "25%": round(q1, 2),
        "50%": round(median, 2),
        "75%": round(q3, 2),
    }


def count_in_range(values, lower=None, upper=None):
    """相邻区间共用左闭右开边界。"""
    return sum(1 for value in values
               if (lower is None or value >= lower) and (upper is None or value < upper))


def rate(numerator, denominator, multiplier=1, ndigits=2):
    if not denominator:
        return "-", "-"
    return round(numerator * multiplier / denominator, ndigits), f"{numerator} / {round(denominator, 2)}"


def range_percent(values, lower, upper, multiple, total, digits=2):
    return rate(count_in_range(values, lower, upper), total, multiple, digits)
