"""面向 MCP 的独立设备动作。参数定义随每个工具公开。"""

from typing import Annotated, Any, Literal

from pydantic import Field, StrictStr

from exfw.aw.device import Direction
from .session import DeviceSession


Axis = Annotated[int, Field(strict=True, ge=0, le=1000)]
Point1000 = tuple[Axis, Axis]
Count = Annotated[int, Field(strict=True, gt=0)]
Seconds = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
Duration = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
PackageName = Annotated[str, Field(pattern=r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$")]
NavigationMethod = Literal["key", "swipe"]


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
    def __init__(self, session: DeviceSession):
        self.session = session

    def click(self, observation_id: str, *, text: StrictStr | None = None,
              resourceId: StrictStr | None = None, description: StrictStr | None = None,
              element_id: str | None = None, point_1000: Point1000 | None = None) -> dict[str, Any]:
        """点击。定位不清时用 find_elements(detail=true) 核实目标，优先传一组唯一匹配的属性。
        也可单独传本轮 element_id 或千分坐标 point_1000，两轴均为 0 到 1000。
        """
        snapshot = self.session._current(observation_id)
        args, evidence = resolve_click(snapshot, text=text, resourceId=resourceId, description=description,
                                       element_id=element_id, point_1000=point_1000)
        return self.session._execute(snapshot, "click", args, evidence)

    def long_click(self, observation_id: str, *, text: StrictStr | None = None,
                   resourceId: StrictStr | None = None, description: StrictStr | None = None,
                   element_id: str | None = None, point_1000: Point1000 | None = None,
                   duration: Duration = 1.0) -> dict[str, Any]:
        """长按。定位方式与 click 相同。duration 是按住的秒数。"""
        snapshot = self.session._current(observation_id)
        args, evidence = resolve_click(snapshot, text=text, resourceId=resourceId, description=description,
                                       element_id=element_id, point_1000=point_1000)
        args["duration"] = duration
        if "script_args" in evidence:
            evidence["script_args"]["duration"] = duration
        return self.session._execute(snapshot, "long_click", args, evidence)

    def slide(self, observation_id: str, *, direction: Direction | None = None,
              start_1000: Point1000 | None = None, end_1000: Point1000 | None = None,
              times: Count = 1, interval: Seconds = 1.0, steps: Count = 10) -> dict[str, Any]:
        """按手指移动方向滑动。传 direction，或成对传千分坐标 start_1000、end_1000。
        连续滑动用 times 指定次数，interval 是两次之间的间隔（秒），steps 是单次手势步数。
        用户未指定间隔或速度时省略 interval 和 steps，使用默认值。
        """
        snapshot = self.session._current(observation_id)
        args = {"times": times, "interval": interval, "steps": steps}
        if direction is not None and start_1000 is None and end_1000 is None:
            return self.session._execute(snapshot, "slide", {"direction": direction, **args})
        if direction is not None or start_1000 is None or end_1000 is None:
            raise ValueError("请单独提供 direction，或同时提供 start_1000 和 end_1000")
        start, start_evidence = snapshot.target(None, start_1000)
        end, end_evidence = snapshot.target(None, end_1000)
        script_args = dict(args, start=start_evidence["script_args"]["point"],
                           end=end_evidence["script_args"]["point"])
        return self.session._execute(snapshot, "slide", dict(args, start=start, end=end), {"script_args": script_args})

    def replace_focused_text(self, observation_id: str, *, text: StrictStr) -> dict[str, Any]:
        """替换当前聚焦输入框的全部内容。先确认焦点。回执的 args 省略输入内容。"""
        snapshot = self.session._current(observation_id)
        return self.session._execute(snapshot, "replace_focused_text", {"text": text}, redact=True)

    def home(self, observation_id: str, *, method: NavigationMethod = "key") -> dict[str, Any]:
        """返回系统桌面。method 默认使用系统键，也可指定手势 swipe。"""
        return self.session._execute(self.session._current(observation_id), "home", {"method": method})

    def back(self, observation_id: str, *, method: NavigationMethod = "key") -> dict[str, Any]:
        """返回上一页。method 默认使用系统键，也可指定手势 swipe。"""
        return self.session._execute(self.session._current(observation_id), "back", {"method": method})

    def open_multitask(self, observation_id: str, *, method: NavigationMethod = "key") -> dict[str, Any]:
        """打开最近任务。method 默认使用系统键，也可指定手势 swipe。"""
        return self.session._execute(self.session._current(observation_id), "open_multitask", {"method": method})

    def start_pkg(self, observation_id: str, *, package_name: PackageName) -> dict[str, Any]:
        """按包名启动应用。包名不确定时用 find_apps 查询。"""
        return self.session._execute(self.session._current(observation_id), "start_pkg", {"package_name": package_name})

    def start_app(self, observation_id: str, *, app_name: StrictStr, max_pages: Count = 6) -> dict[str, Any]:
        """回桌面并按图标的实际文字或描述启动应用。图标名不确定时在桌面用 find_elements 核实。max_pages 包含首页。"""
        snapshot = self.session._current(observation_id)
        if not app_name.strip():
            raise ValueError("图标名称不能为空")
        return self.session._execute(snapshot, "start_app", {"app_name": app_name, "max_pages": max_pages})

    def stop_app(self, observation_id: str, *, package_name: PackageName) -> dict[str, Any]:
        """停止 package_name 指定的应用。"""
        return self.session._execute(self.session._current(observation_id), "stop_app", {"package_name": package_name})
