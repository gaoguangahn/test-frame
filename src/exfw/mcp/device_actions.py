"""公共设备操作的开放范围与参数。动作本身由当前会话的 AdbDriver 执行。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from exfw.aw.device import AdbDriver, Direction
from .snapshot import Snapshot


class ActionArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, hide_input_in_errors=True)

    def resolve(self, snapshot: Snapshot) -> tuple[dict, dict]:
        # 保留枚举和元组类型，未传的参数交给框架默认值。
        return {key: getattr(self, key) for key in self.model_fields_set}, {}


class Click(ActionArgs):
    text: str | None = None
    resourceId: str | None = None
    description: str | None = None
    element_id: str | None = None
    point_1000: tuple[int, int] | None = None

    def resolve(self, snapshot):
        selectors = {key: getattr(self, key) for key in ("text", "resourceId", "description")
                     if getattr(self, key) is not None}
        if selectors:
            if self.element_id is not None or self.point_1000 is not None:
                raise ValueError("定位属性不能与 element_id 或 point_1000 混用")
            if not all(value.strip() for value in selectors.values()):
                raise ValueError("定位属性不能为空")
            # 查询用快照字段，执行用框架字段。选择器点击由驱动现场定位，不推测落点。
            matches = snapshot.search(dict(text=self.text, resource_id=self.resourceId,
                                           description=self.description), None, True, 0, 1)
            if matches["total"] != 1:
                raise ValueError(f"本轮定位匹配 {matches['total']} 个控件，请用 find_elements 核实唯一定位")
            return selectors, {"element": matches["elements"][0]}

        pixel, evidence = snapshot.target(self.element_id, self.point_1000)
        return {"point": pixel}, evidence


class LongClick(Click):
    duration: PositiveFloat = 1.0

    def resolve(self, snapshot):
        kwargs, evidence = super().resolve(snapshot)
        if "duration" in self.model_fields_set:
            kwargs["duration"] = self.duration
            if "script_args" in evidence:
                evidence["script_args"]["duration"] = self.duration
        return kwargs, evidence


class Slide(ActionArgs):
    direction: Direction
    steps: PositiveInt = 10
    times: PositiveInt = 1
    interval: float = Field(default=1.0, ge=0)


class Navigation(ActionArgs):
    method: Literal["key", "swipe"] = "key"


class App(ActionArgs):
    package_name: str = Field(pattern=r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$")


class FocusedText(ActionArgs):
    text: str = Field(repr=False)


# 只暴露可跨进程传递的参数，控件对象、shell 和驱动内部状态不开放。
_TARGET = "新定位用 find_elements(detail=true) 核实，优先选 locator_candidates 中符合目标的一组，勿猜文案。或用当轮 element_id、千分坐标 point_1000 二选一。脚本用回执 script_args.point，勿传探索参数。"
ACTIONS = (
    (AdbDriver.click, Click, "点击。" + _TARGET),
    (AdbDriver.long_click, LongClick, "长按，duration 单位秒。" + _TARGET),
    (AdbDriver.replace_focused_text, FocusedText, "确认焦点后用用户指定内容替换输入框原文，回执不重复输入参数。"),
    (AdbDriver.slide, Slide, "按手指方向滑动。次数用 times，间隔为秒，未指定时省略。"),
    (AdbDriver.start_pkg, App, "按包名启动。包名不确定时用 find_apps 查询，勿用图标名。"),
    (AdbDriver.stop_app, App, "停止指定包名的应用。"),
    (AdbDriver.home, Navigation, "返回系统桌面。"),
    (AdbDriver.back, Navigation, "返回上一页。"),
    (AdbDriver.open_multitask, Navigation, "打开多任务界面。"),
)
