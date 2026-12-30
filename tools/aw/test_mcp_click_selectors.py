"""独立离线 MCP 点按回归：python -m pytest tools/aw/test_mcp_click_selectors.py -q。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from exfw.aw.device import AdbDriver, UiTree
from exfw.aw.device.android.capabilities.ui import UiCapability
from exfw.aw.device.errors import ElementNotFoundError
from exfw.models.dynamic.device import DynamicDevice
from exfw.models.dynamic.device.action_stats import ActionStatsRecorder
from exfw.mcp.device_tools import DeviceTools
from exfw.mcp.manager import DeviceManager
from exfw.mcp.server import DeviceMCP
from exfw.mcp.session import DeviceSession
from tools.aw.test_mcp_control_summary import FakeDevice, XML


ACTIONS = ("click", "double_click", "long_click")
SELECTORS = dict(text="保存文字", description="保存描述", resourceId="app:id/save",
                 className="android.widget.Button", textMatches="保存.*", descriptionMatches="保存.*")


class RecordingDevice(FakeDevice):
    def __init__(self, xml):
        super().__init__(xml)
        self.calls = []
        self.fail_action = False
        self.fail_observe = False

    def dump_ui_hierarchy(self, *, compressed):
        if self.fail_observe:
            raise RuntimeError("offline observation failure")
        return super().dump_ui_hierarchy(compressed=compressed)

    def _record(self, action, args):
        self.calls.append((action, args))
        if self.fail_action:
            raise RuntimeError("offline action failure")

    def click(self, **args):
        self._record("click", args)

    def double_click(self, **args):
        self._record("double_click", args)

    def long_click(self, **args):
        self._record("long_click", args)


@pytest.fixture
def rig(monkeypatch):
    # 跳过动作后的等待，快照解析和回执走实际实现。
    monkeypatch.setattr("exfw.mcp.session.time.sleep", lambda _: None)

    def create(xml=XML):
        manager = DeviceManager()
        device = RecordingDevice(xml)
        session = DeviceSession(device, manager._revisions)
        manager.sessions[device.serial] = session
        session.observe()
        return SimpleNamespace(manager=manager, session=session, device=device,
                               tools=DeviceTools(manager))

    return create


def observation(rig):
    return rig.session.snapshot.screen.id


def element(rig, **filters):
    result = rig.manager.find_elements(observation(rig), detail=True, **filters)
    assert result["total"] == 1
    return result["elements"][0]


def xml_nodes(*attrs):
    return "<hierarchy>" + "".join(
        f'<node {values} clickable="true" bounds="[0,{index * 40}][100,{index * 40 + 40}]" />'
        for index, values in enumerate(attrs)
    ) + "</hierarchy>"


@pytest.mark.parametrize("action", ACTIONS)
def test_element_id_uses_center_and_returns_the_original_node_once(rig, action):
    state = rig()
    before = observation(state)
    target = element(state, element_id="e1")
    options = {} if action == "click" else {"duration": 0.37}
    state.device.xml = "<hierarchy/>"
    result = getattr(state.tools, action)(before, element_id="e1", **options)
    assert state.device.calls == [(action, {"point": (50, 20)} | options)]
    assert result["args"] == {"point": (50, 20)} | options
    assert result["script_args"] == {"point": (0.25, 0.05)} | options
    assert result["element"] == target
    assert result["after"]["observation_id"] != before
    assert result["after"]["controls"] == []
    with pytest.raises(ValueError):
        getattr(state.tools, action)(before, element_id="e1", **options)
    assert len(state.device.calls) == 1


@pytest.mark.parametrize("filters", [
    {"className": "android.widget.ImageButton"},
    {"textMatches": "保存.*"},
    {"descriptionMatches": ".*描述按钮"},
    SELECTORS,
    {"text": "保存文字", "textMatches": "重复"},
    {"description": "保存描述", "descriptionMatches": "第一"},
])
def test_find_elements_matches_aw_fullmatch_and_intersection(rig, filters):
    state = rig()
    expected = UiTree(XML, (200, 400)).find_all(**filters)
    result = state.manager.find_elements(observation(state), detail=True, **filters)
    assert result["total"] == len(expected)
    assert [item["bounds"] for item in result["elements"]] == [
        [round(value * 1000 / side) for value, side in zip(node.bounds, (200, 400, 200, 400))]
        for node in expected
    ]
    assert all("className" in item and "class_name" not in item for item in result["elements"])
    assert state.device.calls == []


def test_regex_is_fullmatch_and_class_name_remains_a_query_alias(rig):
    state = rig()
    current = observation(state)
    for filters in ({"textMatches": "保存"}, {"descriptionMatches": "保存"}):
        assert state.manager.find_elements(current, **filters)["total"] == 0
    old = state.manager.find_elements(current, class_name="android.widget.Button", detail=True)
    new = state.manager.find_elements(current, className="android.widget.Button", detail=True)
    assert old == new and old["total"] > 1
    with pytest.raises(ValueError, match="冲突"):
        state.manager.find_elements(current, class_name="Button", className="ImageButton")
    assert all(item["className"] == "android.widget.Button" for item in old["elements"])
    for field in ("textMatches", "descriptionMatches"):
        with pytest.raises(ValueError):
            state.manager.find_elements(current, **{field: "["})
    assert observation(state) == current and state.device.calls == []


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("selectors", [
    {}, {"element_id": "e999"}, {"element_id": "e1", "point_1000": (200, 300)},
])
def test_rejected_target_never_executes_or_consumes_snapshot(rig, action, selectors):
    state = rig()
    current = observation(state)
    with pytest.raises(ValueError):
        getattr(state.tools, action)(current, **selectors)
    assert state.device.calls == [] and observation(state) == current


def test_identical_nodes_are_selected_by_id(rig):
    attrs = 'text="重复" class="Button"'
    state = rig(xml_nodes(attrs, attrs))
    result = state.tools.click(observation(state), element_id="e2")
    assert state.device.calls == [("click", {"point": (50, 60)})]
    assert result["element"]["text"] == "重复"
    assert result["script_args"] == {"point": (0.25, 0.15)}


@pytest.mark.parametrize("action", ACTIONS)
def test_explicit_thousand_point_preserves_pixel_mapping_and_ratio_receipt(rig, action):
    state = rig()
    options = {} if action == "click" else {"duration": 0.29}
    result = getattr(state.tools, action)(observation(state), point_1000=(1000, 250), **options)
    assert state.device.calls == [(action, {"point": (199, 100)} | options)]
    assert result["script_args"] == {"point": (0.995, 0.25)} | options
    assert "element" not in result


@pytest.mark.parametrize("action,default", [("double_click", 0.1), ("long_click", 1.0)])
def test_default_duration_is_preserved_in_execution_and_receipt(rig, action, default):
    state = rig()
    result = getattr(state.tools, action)(observation(state), element_id="e1")
    assert state.device.calls == [(action, {"point": (50, 20), "duration": default})]
    assert result["script_args"] == {"point": (0.25, 0.05), "duration": default}


@pytest.mark.parametrize("action", ["double_click", "long_click"])
@pytest.mark.parametrize("duration", [0, -1, float("nan"), float("inf"), True, "0.2"])
def test_mcp_rejects_invalid_duration_before_any_execution(rig, action, duration):
    state = rig()
    current = observation(state)
    server = DeviceMCP(state.manager)
    with pytest.raises((ToolError, ValueError)):
        asyncio.run(server.call_tool(action, dict(observation_id=current, element_id="e1", duration=duration)))
    assert state.device.calls == [] and observation(state) == current


@pytest.mark.parametrize("failure", ["action", "observe"])
def test_uncertain_action_or_failed_refresh_never_reuses_old_observation(rig, failure):
    state = rig()
    before = observation(state)
    setattr(state.device, f"fail_{failure}", True)
    if failure == "action":
        with pytest.raises(RuntimeError):
            state.tools.click(before, element_id="e1")
    else:
        result = state.tools.click(before, element_id="e1")
        assert "observation_error" in result
    with pytest.raises(ValueError):
        state.tools.click(before, element_id="e1")
    assert state.device.calls == [("click", {"point": (50, 20)})]
    assert state.session.snapshot is None


def test_password_never_leaks_through_queries_or_receipts(rig):
    state = rig()
    secret = "secret-password-9527"
    current = observation(state)
    for filters in ({"text": secret}, {"textMatches": ".*secret.*"}):
        assert state.manager.find_elements(current, detail=True, **filters)["total"] == 0
    password = element(state, resourceId="app:id/password")
    assert "text" not in password
    assert not state.session.snapshot.image[120:160, :100].any()
    result = state.tools.long_click(current, element_id=password["element_id"], duration=0.31)
    assert result["script_args"] == {"point": (0.25, 0.35), "duration": 0.31}
    assert secret not in repr((password, result))
    assert state.device.calls == [("long_click", {"point": (50, 140), "duration": 0.31})]


@pytest.mark.parametrize("action", ACTIONS)
def test_script_can_choose_combined_aw_selectors_and_counts_success_once(rig, action):
    state = rig()
    server = DeviceMCP(state.manager)
    schemas = {tool.name: tool.inputSchema["properties"] for tool in asyncio.run(server.list_tools())}
    parameters = {"observation_id", "element_id", "point_1000"}
    if action != "click":
        parameters.add("duration")
    assert schemas[action].keys() == parameters
    assert SELECTORS.keys() <= schemas["find_elements"].keys()
    with pytest.raises(ValueError, match="未知参数"):
        asyncio.run(server.call_tool(action, dict(observation_id=observation(state), element_id="e5", text="重复")))
    assert not state.device.calls
    _, receipt = asyncio.run(server.call_tool(action, dict(observation_id=observation(state), element_id="e5")))
    assert len(state.device.calls) == 1
    expected = dict(resourceId="app:id/shared", description="第一")
    chosen = {key: receipt["element"][key] for key in expected}
    if action != "click":
        chosen["duration"] = receipt["args"]["duration"]

    # 仅替换 UIAutomator 连接，保留模型包装、AW 选择器和真实的成功计数逻辑。
    device = Mock()
    device.return_value.center.return_value = (50, 180)
    device.return_value.wait.side_effect = [True, False]
    driver = AdbDriver.__new__(AdbDriver)
    driver.ui = UiCapability(SimpleNamespace(device=device, logger=Mock()))
    stats = ActionStatsRecorder()
    replay = getattr(DynamicDevice(driver, stats), action)
    replay(**chosen)
    device.assert_called_once_with(**expected)
    if action == "click":
        device.return_value.click.assert_called_once_with()
    else:
        getattr(device, action).assert_called_once_with(50, 180, duration=chosen["duration"])
    assert stats.snapshot() == {action: 1}
    with pytest.raises(ElementNotFoundError):
        replay(**chosen)
    assert stats.snapshot() == {action: 1}
