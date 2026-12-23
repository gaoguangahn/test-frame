"""面向 MCP 的独立设备动作。参数定义随每个工具公开。"""

from typing import Annotated, Any

from pydantic import Field, StrictStr

from exfw.aw.device import Direction
from .manager import DeviceManager


Axis = Annotated[int, Field(strict=True, ge=0, le=1000)]
Point1000 = tuple[Axis, Axis]
Count = Annotated[int, Field(strict=True, gt=0)]
Seconds = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
Duration = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
Percent = Annotated[float, Field(strict=True, gt=0, le=100)]
Radius = Annotated[int, Field(strict=True, gt=0, le=500)]
Segment = tuple[Point1000, Point1000, Duration]
FingerPath = tuple[Point1000, Point1000]


def resolve_click(snapshot, *, text, resourceId, description, element_id, point_1000):
    selectors = {key: value for key, value in
                 (("text", text), ("resourceId", resourceId), ("description", description))
                 if value is not None}
    if not selectors:
        pixel, evidence = snapshot.target(element_id, point_1000)
        return {"point": pixel}, evidence

    if element_id is not None or point_1000 is not None:
        raise ValueError("定位属性不能与 element_id 或 point_1000 混用")
    if not all(value.strip() for value in selectors.values()):
        raise ValueError("定位属性不能为空")
    matches = snapshot.search(dict(text=text, resource_id=resourceId, description=description),
                              None, True, 0, 1)
    if matches["total"] != 1:
        raise ValueError(f"本轮定位匹配 {matches['total']} 个控件，请用 find_elements 核实唯一定位")
    return selectors, {"element": matches["elements"][0]}


class DeviceTools:
    def __init__(self, manager: DeviceManager):
        self.manager = manager

    def click(self, observation_id: str, *, text: StrictStr | None = None,
              resourceId: StrictStr | None = None, description: StrictStr | None = None,
              element_id: str | None = None, point_1000: Point1000 | None = None) -> dict[str, Any]:
        """点击。定位不清时用 find_elements(detail=true) 核实目标，优先传一组唯一匹配的属性。
        也可单独传本轮 element_id 或千分坐标 point_1000，两轴均为 0 到 1000。
        """
        return self._click("click", observation_id, text, resourceId, description, element_id, point_1000)

    def double_click(self, observation_id: str, *, text: StrictStr | None = None,
                     resourceId: StrictStr | None = None, description: StrictStr | None = None,
                     element_id: str | None = None, point_1000: Point1000 | None = None,
                     duration: Duration = 0.1) -> dict[str, Any]:
        """双击。定位方式与 click 相同，duration 是两次点击的间隔秒数。"""
        return self._click("double_click", observation_id, text, resourceId, description,
                           element_id, point_1000, duration=duration)

    def long_click(self, observation_id: str, *, text: StrictStr | None = None,
                   resourceId: StrictStr | None = None, description: StrictStr | None = None,
                   element_id: str | None = None, point_1000: Point1000 | None = None,
                   duration: Duration = 1.0) -> dict[str, Any]:
        """长按。定位方式与 click 相同。duration 是按住的秒数。"""
        return self._click("long_click", observation_id, text, resourceId, description,
                           element_id, point_1000, duration=duration)

    def _click(self, action, observation_id, text, resource_id, description, element_id, point, **options):
        session = self.manager.for_observation(observation_id)
        snapshot = session.snapshot
        args, evidence = resolve_click(snapshot, text=text, resourceId=resource_id, description=description,
                                       element_id=element_id, point_1000=point)
        if "script_args" in evidence:
            evidence["script_args"].update(options)
        return session.execute(action, {**args, **options}, evidence)

    def slide(self, observation_id: str, *, direction: Direction | None = None,
              start_1000: Point1000 | None = None, end_1000: Point1000 | None = None,
              times: Count = 1, interval: Seconds = 1.0, steps: Count = 10) -> dict[str, Any]:
        """按手指移动方向滑动。传 direction，或成对传千分坐标 start_1000、end_1000。
        连续滑动用 times 指定次数，interval 是两次之间的间隔（秒），steps 是单次手势步数。
        用户未指定间隔或速度时省略 interval 和 steps，使用默认值。
        """
        session = self.manager.for_observation(observation_id)
        args = {"times": times, "interval": interval, "steps": steps}
        if direction is not None and start_1000 is None and end_1000 is None:
            return session.execute("slide", {"direction": direction, **args})
        if direction is not None or start_1000 is None or end_1000 is None:
            raise ValueError("请单独提供 direction，或同时提供 start_1000 和 end_1000")
        return self._move(session, "slide", start_1000, end_1000, args)

    def drag(self, observation_id: str, *, start_1000: Point1000, end_1000: Point1000,
             duration: Duration) -> dict[str, Any]:
        """从起点拖动到终点，坐标为千分值，duration 单位秒。"""
        return self._move(self.manager.for_observation(observation_id), "drag", start_1000, end_1000,
                          {"duration": duration})

    def _move(self, session, action, start_1000, end_1000, args):
        snapshot = session.snapshot
        start, start_evidence = snapshot.target(None, start_1000)
        end, end_evidence = snapshot.target(None, end_1000)
        script_args = dict(args, start=start_evidence["script_args"]["point"],
                           end=end_evidence["script_args"]["point"])
        return session.execute(action, dict(args, start=start, end=end), {"script_args": script_args})

    def replace_focused_text(self, observation_id: str, *, text: StrictStr) -> dict[str, Any]:
        """替换当前聚焦输入框的全部内容。先确认焦点。回执的 args 省略输入内容。"""
        session = self.manager.for_observation(observation_id)
        return session.execute("replace_focused_text", {"text": text}, redact=True)

    def touch_path(self, observation_id: str, *, segments_1000: Annotated[list[Segment], Field(min_length=1)],
                   interval: Duration = 0.01) -> dict[str, Any]:
        """单指连续轨迹。每段为 [起点,终点,秒数]，千分坐标，相邻段首尾相接。同点停留，interval 为插值间隔秒数。"""
        session = self.manager.for_observation(observation_id)
        snapshot = session.snapshot
        segments = []
        for start, end, seconds in segments_1000:
            a, b = snapshot.pixel(start), snapshot.pixel(end)
            if segments and segments[-1][1] != a:
                raise ValueError("相邻轨迹的终点和起点必须相同")
            segments.append((a, b, seconds))
        return session.execute("touch_path", dict(segments=segments, interval=interval))

    def multi_touch(self, observation_id: str, *, paths_1000: tuple[FingerPath, FingerPath],
                    duration: Duration = 0.5) -> dict[str, Any]:
        """两指同步直线手势。每根手指提供一组 [起点,终点] 千分坐标，duration 单位秒。"""
        session = self.manager.for_observation(observation_id)
        snapshot = session.snapshot
        paths = [(snapshot.pixel(a), snapshot.pixel(b)) for a, b in paths_1000]
        return session.execute("multi_touch", dict(paths=paths, duration=duration))

    def pinch_in(self, observation_id: str, *, center_1000: Point1000 | None = None,
                 radius_1000: Radius | None = None, percent: Percent = 80,
                 duration: Duration = 0.5) -> dict[str, Any]:
        """双指收拢缩小。中心用千分坐标，外半径按屏宽千分值，percent 为收拢百分比，duration 单位秒。"""
        return self._pinch("pinch_in", observation_id, center_1000, radius_1000, percent, duration)

    def pinch_out(self, observation_id: str, *, center_1000: Point1000 | None = None,
                  radius_1000: Radius | None = None, percent: Percent = 80,
                  duration: Duration = 0.5) -> dict[str, Any]:
        """双指展开放大。中心用千分坐标，外半径按屏宽千分值，percent 为展开百分比，duration 单位秒。"""
        return self._pinch("pinch_out", observation_id, center_1000, radius_1000, percent, duration)

    def _pinch(self, action, observation_id, center, radius, percent, duration):
        session = self.manager.for_observation(observation_id)
        snapshot = session.snapshot
        width = snapshot.screen.size[0]
        args = dict(percent=percent, duration=duration)
        x = width // 2
        if center is not None:
            args["center"] = snapshot.pixel(center)
            x = args["center"][0]
        available = min(x, width - 1 - x)
        if radius is not None:
            # 偶数屏宽的中心两侧相差一个像素，半屏半径取较短侧。
            args["radius"] = min((width - 1) // 2, max(1, round((width - 1) * radius / 1000)))
        if available < args.get("radius", 2):
            raise ValueError("缩放触点超出屏幕，请调整中心或半径")
        return session.execute(action, args)

    def unlock(self, observation_id: str | None = None, serial: str | None = None) -> dict[str, Any]:
        """唤醒并尝试解除非安全锁屏。息屏且无快照时可省略编号，多机此时必须指定 serial。"""
        if observation_id is None:
            session = self.manager.by_serial(serial)
            if session.snapshot is not None or session.device.screen_state() != "SLEEP":
                raise ValueError("请使用最新 observation_id，必要时先 observe")
        else:
            session = self.manager.for_observation(observation_id)
            if serial is not None and serial != session.device.serial:
                raise ValueError("serial 与 observation_id 所属设备不一致")
        return session.execute("unlock", {})
