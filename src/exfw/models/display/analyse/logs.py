"""解析厂商显示日志；亮度日志第二字段保留原始单位，不命名为 nit。"""

from dataclasses import dataclass
import math
import re
from typing import Literal


_NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
_BRIGHTNESS = re.compile(rf"setDisplayBrightness\.\s*\{{[^,]+,\s*({_NUMBER})")
_AMBIENT = re.compile(rf"\bmAmbientLux\s*=\s*({_NUMBER})")
_MODE = re.compile(r"\bMODE_[A-Z0-9_]+\b")


@dataclass(frozen=True)
class DisplaySample:
    kind: Literal["brightness", "ambient_lux", "mode"]
    value: float | str
    raw: str


def parse_display_line(line: str) -> list[DisplaySample]:
    """离线解析单行显示日志。

    返回 DisplaySample 列表，读取 kind、value 和 raw。亮度取 setDisplayBrightness
    第二字段且保留原始单位；环境光只识别算法 mAmbientLux，避免混用传感器 lux。
    MODE_* 只接受包含 DE H =DE 的显示引擎日志；无法识别的行返回空列表。
    """
    samples = []
    for kind, pattern in (("brightness", _BRIGHTNESS), ("ambient_lux", _AMBIENT)):
        match = pattern.search(line)
        if match:
            value = float(match.group(1))
            if math.isfinite(value) and value >= 0:
                samples.append(DisplaySample(kind, value, line))
    # MODE_* 只接受显示引擎日志，避免其他组件使用同名常量时误判。
    if "DE H =DE" in line:
        samples.extend(DisplaySample("mode", value, line) for value in _MODE.findall(line))
    return samples
