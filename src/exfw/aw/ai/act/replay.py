"""Android 动作的录制和回放，包括主滚动区域的整屏降级。"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field, replace

from ..runtime import Tool, ToolResult

from ..device_tools import TARGET_CAPABILITIES, DeviceAction, DeviceTools, TargetUnavailable
from exfw.aw.observation import MAX_CONTROLS, MAX_PAGE_TEXT, Control, Screen

_ACTION_ARGUMENTS = {
    "open_app": ("name",), "click": (), "long_click": (), "input_text": ("text",),
    "swipe": ("direction",), "back": (), "home": (), "live": ("action", "reason"),
}
_MAX_ACTIONS = 64
_MAX_EVIDENCE = 3
_MAIN_SCROLL_SHARE = 0.60
_WAIT_S = 1.2
_INTERVAL_S = 0.15


@dataclass(frozen=True)
class Target:
    class_name: str
    resource_id: str
    label: str
    row_label: str
    row_resource_id: str
    parent_label: str

    @classmethod
    def describe(cls, control: Control) -> Target:
        resource_id = control.selector.get("resourceId", "")
        label = control.label
        if "可编辑" in control.states and label == control.value:
            # 有资源 ID 时，输入内容通常会随动作改变。没有 ID 的搜索框仍可用实际可见提示定位。
            label = control.selector.get("description", "") or ("" if resource_id or control.secure else label)
        return cls(control.selector.get("className", control.role),
                   resource_id, label, control.row_label,
                   control.row_resource_id, "" if control.row_label else control.parent_label)

    @property
    def has_identity(self) -> bool:
        return bool(self.class_name and (self.resource_id or self.label or self.row_label))

    def matches(self, control: Control) -> bool:
        current = self.describe(control)
        return (self.class_name == current.class_name
                and (not self.resource_id or self.resource_id == current.resource_id)
                and (not self.label or self.label == current.label)
                and (not self.row_label or self.row_label == current.row_label)
                and (not self.row_resource_id or self.row_resource_id == current.row_resource_id)
                and (not self.parent_label or self.parent_label == current.parent_label))

    def identifies(self, control: Control) -> bool:
        # 列表里只看到一个无名开关，也无法仅凭通用 resource-id 判断它是哪一行。
        return self.has_identity and (not control.in_list or bool(self.row_label)
                                      or self.label not in {"", self.resource_id.rsplit("/", 1)[-1]})


@dataclass(frozen=True)
class Action:
    name: str
    arguments: dict[str, str]
    package: str | None = None
    activity: str | None = None
    target: Target | None = None
    scroll_share: float | None = None

    def on_page(self, screen: Screen) -> bool:
        return ((self.package is None or self.package == screen.package)
                and (self.activity is None or self.activity == screen.activity))

    @property
    def can_swipe_viewport(self) -> bool:
        return (self.name == "swipe" and self.scroll_share is not None
                and self.scroll_share >= _MAIN_SCROLL_SHARE and bool(self.package and self.activity))


def _record_action(event: DeviceAction, screen: Screen, *, first: bool) -> Action | None:
    control = event.target
    target = Target.describe(control) if control is not None else None
    scroll_share = _scroll_share(control, screen) if event.name == "swipe" and control is not None else None
    package = None if event.name == "open_app" else screen.package
    # 滑动降级要有页面条件；记录实际覆盖比例，回放时用当下的整屏尺寸算手势。
    use_activity = first or event.name == "swipe" or (target is None and event.name != "home")
    activity = screen.activity if use_activity and event.name != "open_app" else None
    action = Action(event.name, event.arguments, package, activity, target, scroll_share)
    if control is None or target is None:
        return action
    if target.identifies(control) and sum(target.matches(item) for item in screen.controls) == 1:
        return action
    # 录制时就无法唯一描述的主区域，保留已确认的滑动方向，直接按整屏回放。
    return replace(action, target=None) if action.can_swipe_viewport else None


def _scroll_share(control: Control, screen: Screen) -> float | None:
    left, top, right, bottom = control.bounds  # 可见边界已经裁剪到视口。
    width, height = screen.size
    if width <= 0 or height <= 0:
        return None
    return ((right - left) * (bottom - top)) / (width * height)


@dataclass(frozen=True)
class Evidence:
    target: Target | None = None
    text: str | None = None
    value: str | None = None
    state: str | None = None

    def holds(self, screen: Screen) -> bool:
        if self.target is None:
            return self.text in screen.text
        matches = [control for control in screen.controls if self.target.matches(control)]
        if len(matches) != 1:
            return False
        control = matches[0]
        return ((self.value is None or control.value == self.value)
                and (self.state is None or self.state in control.states))


@dataclass(frozen=True)
class EndState:
    package: str | None
    activity: str | None
    evidence: tuple[Evidence, ...]

    def holds(self, screen: Screen) -> bool:
        return bool(self.evidence and screen.available and screen.package == self.package
                    and screen.activity == self.activity and all(item.holds(screen) for item in self.evidence))


@dataclass(frozen=True)
class Recording:
    actions: tuple[Action, ...]
    end: EndState | None

    def to_json(self) -> dict:
        actions = []
        for action in self.actions:
            data = asdict(action)
            if action.scroll_share is None:
                del data["scroll_share"]
            actions.append(data)
        return {"actions": actions, "end": (
            {"package": self.end.package, "activity": self.end.activity,
             "evidence": [asdict(item) for item in self.end.evidence]} if self.end is not None else None
        )}

    @classmethod
    def from_json(cls, raw: dict) -> Recording | None:
        try:
            actions = raw["actions"]
            if not isinstance(actions, list) or not 1 <= len(actions) <= _MAX_ACTIONS:
                return None
            decoded = tuple(_decode_action(item) for item in actions)
            if decoded[0].name == "live" or any(action.name == "live" for action in decoded[:-1]):
                return None
            end = raw.get("end")
            if end is None:
                return cls(decoded, None)
            evidence = end["evidence"]
            if not isinstance(evidence, list) or not 1 <= len(evidence) <= _MAX_EVIDENCE:
                return None
            if not isinstance(end.get("package"), str) or not _optional_string(end.get("activity")):
                return None
            return cls(decoded, EndState(end["package"], end["activity"], tuple(_decode_evidence(item) for item in evidence)))
        except (AttributeError, KeyError, TypeError, ValueError):
            return None


def _decode_target(raw: dict | None) -> Target | None:
    if raw is None:
        return None
    target = Target(**raw)
    if any(not isinstance(value, str) for value in raw.values()) or not target.has_identity:
        raise ValueError("无效控件描述")
    return target


def _decode_action(raw: dict) -> Action:
    action = Action(raw["name"], raw["arguments"], raw.get("package"), raw.get("activity"),
                    _decode_target(raw.get("target")), raw.get("scroll_share"))
    if not isinstance(action.arguments, dict):
        raise ValueError("无效回放参数")
    if action.arguments.keys() != set(_ACTION_ARGUMENTS[action.name]):
        raise ValueError("无效回放参数")
    if any(not isinstance(value, str) for value in action.arguments.values()):
        raise ValueError("无效回放参数类型")
    if action.name in {"click", "long_click", "input_text"} and action.target is None:
        raise ValueError("回放目标缺失")
    if action.target is not None and action.name not in TARGET_CAPABILITIES:
        raise ValueError("回放动作不支持指定控件")
    if action.name == "swipe" and action.arguments["direction"] not in {"up", "down", "left", "right"}:
        raise ValueError("无效滑动方向")
    if action.name == "open_app" and not action.arguments["name"].strip():
        raise ValueError("缺少应用名称")
    if action.name not in {"open_app", "live"} and not isinstance(action.package, str):
        raise ValueError("缺少动作所在应用")
    if not _optional_string(action.activity):
        raise ValueError("无效页面条件")
    share = action.scroll_share
    if share is not None and (action.name != "swipe" or type(share) not in {int, float} or not 0 <= share <= 1):
        raise ValueError("无效滑动覆盖比例")
    if share is not None and action.target is None and not action.can_swipe_viewport:
        raise ValueError("整屏降级缺少覆盖比例或页面条件")
    return action


def _decode_evidence(raw: dict) -> Evidence:
    item = Evidence(_decode_target(raw.get("target")), raw.get("text"), raw.get("value"), raw.get("state"))
    if item.target is None and (not isinstance(item.text, str) or not item.text):
        raise ValueError("无效终态文字")
    if item.target is not None and item.text is not None:
        raise ValueError("无效终态证据")
    if not _optional_string(item.value) or item.state not in {None, "已选中", "未选中"}:
        raise ValueError("无效终态控件状态")
    return item


def _optional_string(value: object) -> bool:
    return value is None or isinstance(value, str)


class Recorder:
    def __init__(self, instruction: str):
        self.instruction = instruction
        self.actions: list[Action] = []
        self.end: EndState | None = None

    def record(self, event: DeviceAction) -> None:
        if event.executed is False or len(self.actions) >= _MAX_ACTIONS:
            return
        if self.actions and self.actions[-1].name == "live":
            return
        if len(self.actions) == _MAX_ACTIONS - 1:
            self._live(event.name, "动作数量达到录制上限")
            return
        if event.executed == "unknown" or event.name == "click_at":
            self._live(event.name, "该动作需要模型现场确认或定位")
            return
        screen, control = event.screen, event.target
        if event.name == "input_text" and ((control is not None and control.secure)
                                           or event.arguments["text"] not in self.instruction):
            self._live(event.name, "该输入需要在本次运行时确定")
            return
        if screen is None or (event.name != "open_app" and not screen.package):
            self._live(event.name, "动作所在页面无法确定")
        elif (action := _record_action(event, screen, first=not self.actions)) is None:
            self._live(event.name, "目标缺少唯一的控件描述")
        else:
            self.actions.append(action)

    def _live(self, action: str, reason: str) -> None:
        # 只保留可回放的前半段，纯坐标和动态输入留给模型在现场处理。
        self.actions.append(Action("live", {"action": action, "reason": reason}))

    def finish_tool(self, tools: DeviceTools) -> Tool:
        def finish(status: str, summary: str, observation_id: str = "",
                   evidence_ids: list[str] | None = None) -> ToolResult:
            screen = tools.current
            if status == "completed" and screen is not None and screen.id == observation_id:
                evidence = tuple(dict.fromkeys(evidence_ids or ()))
                facts = tuple(self._evidence(screen, ref) for ref in evidence)
                if facts and screen.package and all(fact is not None and fact.holds(screen) for fact in facts):
                    self.end = EndState(screen.package, screen.activity, tuple(fact for fact in facts if fact is not None))
            return ToolResult({"status": status, "reason": summary, "cache_evidence": len(self.end.evidence) if self.end else 0})

        return Tool("finish", "确认当前真实页面已达到任务目标。可附少量能证明结果的控件 eN 或页面文字 tN，须引用当前观察。",
                    {"status": {"type": "string", "enum": ["completed", "blocked"]},
                     "summary": {"type": "string", "minLength": 1, "maxLength": 500},
                     "observation_id": {"type": "string"},
                     "evidence_ids": {"type": "array", "items": {"type": "string"}, "maxItems": _MAX_EVIDENCE}},
                    finish, optional=("observation_id", "evidence_ids"))

    def _evidence(self, screen: Screen, ref: str) -> Evidence | None:
        for index, text in enumerate(screen.text[:MAX_PAGE_TEXT], 1):
            if ref == f"t{index}":
                return Evidence(text=text)
        control = next((control for control in screen.controls[:MAX_CONTROLS] if control.id == ref), None)
        if control is None or control.secure:
            return None
        target = Target.describe(control)
        if not target.identifies(control):
            return None
        state = next((state for state in control.states if state in {"已选中", "未选中"}), None)
        value = control.value if control.value and control.value in self.instruction else None
        return Evidence(target=target, value=value, state=state)

    def recording(self) -> Recording | None:
        if not self.actions or self.actions[0].name == "live":
            return None
        return Recording(tuple(self.actions), self.end)


@dataclass(frozen=True)
class ReplayOutcome:
    reason: str
    steps: list[dict] = field(default_factory=list)
    detail: str = ""


def replay(tools: DeviceTools, recording: Recording, initial: Screen, deadline: float) -> ReplayOutcome:
    if not recording.actions[0].on_page(initial):
        return ReplayOutcome("wrong_start", detail="起始页面与录制时不同")
    steps = []
    for index, action in enumerate(recording.actions, 1):
        if time.monotonic() >= deadline:
            return ReplayOutcome("timeout", steps, "回放时间预算已用完")
        if action.name == "live":
            detail = f"{action.arguments['action']}：{action.arguments['reason']}"
            return ReplayOutcome("needs_model", steps, detail)
        output = tools.perform(action.name, action.arguments,
                               resolve=lambda: _resolve(tools, action, deadline))
        executed = output.data["executed"]
        step = {"index": index, "tool": action.name, "target": asdict(action.target) if action.target else None,
                "arguments": action.arguments, "executed": executed, "reason": output.data.get("reason")}
        if scope := output.data.get("swipe_scope"):
            step["swipe_scope"] = "viewport_fallback" if scope == "viewport" and action.can_swipe_viewport else scope
        steps.append(step)
        if time.monotonic() >= deadline:
            return ReplayOutcome("timeout", steps, "回放时间预算已用完")
        if executed != True:
            if executed == "unknown":
                reason = "action_uncertain"
            elif tools.current is not None and not tools.current.available:
                reason = "observation_unavailable"
            else:
                reason = "target_unavailable"
            return ReplayOutcome(reason, steps, output.data.get("reason", "回放动作未执行"))
    if recording.end is None:
        return ReplayOutcome("missing_evidence", steps, "动作已执行，需根据当前页面确认任务是否完成")
    if recording.end.holds(initial):
        return ReplayOutcome("end_already_visible", steps, "终态证据在动作前已存在，请检查本次动作效果")
    for screen in _poll(tools, deadline):
        if recording.end.holds(screen):
            return ReplayOutcome("hit", steps)
    if time.monotonic() >= deadline:
        return ReplayOutcome("timeout", steps, "回放时间预算已用完")
    return ReplayOutcome("end_mismatch", steps, "动作已执行，但当前页面没有满足录制时的终态证据")


def _resolve(tools: DeviceTools, action: Action, deadline: float) -> tuple[Screen, Control | None]:
    reason = "当前页面未找到录制目标"
    latest = None
    target_located = False
    for screen in _poll(tools, deadline):
        latest = screen
        if not action.on_page(screen):
            reason = "尚未到达录制动作所在的页面"
            continue
        if action.target is None:
            if action.can_swipe_viewport and not screen.available:
                reason = "没有可用的页面观察，无法确认整屏滑动范围"
                continue
            return screen, None
        matches = [item for item in screen.controls if action.target.matches(item)]
        target_located = len(matches) == 1
        if len(matches) > 1:
            reason = "录制目标匹配到多个控件，无法唯一定位"
            break
        if target_located:
            control = matches[0]
            if (action.target.identifies(control) and "不可用" not in control.states
                    and TARGET_CAPABILITIES[action.name] in control.states):
                # 录制接手流程时使用真正命中目标的页面，包括等待页面切换后的状态。
                return screen, control
            reason = "录制目标当前不可操作"
    # 先完成定位决策，再交给同一个滑动工具发出手势，避免执行结果不明确时滑两次。
    if (action.can_swipe_viewport and not target_located and latest is not None and latest.available
            and action.on_page(latest) and time.monotonic() < deadline):
        return latest, None
    raise TargetUnavailable(reason)


def _poll(tools: DeviceTools, deadline: float) -> Iterator[Screen]:
    until = min(time.monotonic() + _WAIT_S, deadline)
    while time.monotonic() < until:
        screen = tools.read_current()
        if time.monotonic() >= deadline:
            return
        yield screen
        remaining = until - time.monotonic()
        if remaining > 0:
            time.sleep(min(_INTERVAL_S, remaining))
