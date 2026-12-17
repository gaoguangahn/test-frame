from enum import Enum

Point = tuple[int | float, int | float]
TouchSegment = tuple[Point, Point, float]


class Orientation(str, Enum):
    """相对设备自然方向的显示方向。"""

    NATURAL = "natural"
    LEFT = "left"
    UPSIDE_DOWN = "upsidedown"
    RIGHT = "right"


class Direction(str, Enum):
    LEFT = "left"
    RIGHT = "right"
    UP = "up"
    DOWN = "down"
    DOWN_SLIGHT = "down_slight"




class DeviceType(Enum):
    """设备操作实现类型。"""

    ADB = "adb"
    ROBOT = "robot"
