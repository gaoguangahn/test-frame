"""汇总行及快照明细共用的数据格式。"""


def summary_row(scene, metric, value, label=None, standard="-"):
    return {
        "测试场景": scene,
        "测试指标": metric,
        "标准(S/A/B)": standard,
        "指标值": value,
        "指标数值": value if label is None else label,
    }


def snapshot_numbers(data):
    """将快照中的整数字符串写成 Excel 数值，保留前导零和超过 15 位的原文。"""
    record = data.copy()
    for name, value in data.items():
        if isinstance(value, str) and len(value) <= 15 and value.isdecimal():
            number = int(value)
            if str(number) == value:
                record[name] = number
    return record
