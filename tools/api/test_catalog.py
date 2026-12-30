"""API 查询离线回归：只读源码，不导入或调用设备实现。"""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from exfw.mcp import api_tools as api
from exfw.mcp.case_preflight import check_source


@pytest.mark.parametrize(("query", "expected"), [
    ("点击", "DynamicDevice.click"), ("熄屏", "AdbDriver.lock"),
    ("应用内滑动", "DynamicScenarioMixin.swipe"),
    ("桌面滑动", "DynamicScenarioMixin.home_slide"),
    ("桌面下拉搜索", "DynamicScenarioMixin.home_search_slide"),
    ("桌面搜索", "DynamicScenarioMixin.home_search_slide"),
    ("负一屏", "DynamicScenarioMixin.hiboard_slide"),
    ("环境光", "HonorEnvironmentCapability.get_mock_ambient_lux"),
])
def test_search(query, expected):
    rows = api.search_api(query, model="dynamic", limit=1)
    assert [row["name"] for row in rows] == [expected]
    assert rows[0]["summary"] and rows[0]["call"].startswith("self.device.")


def test_generic_and_display():
    assert api.search_api("启动应用", model="generic")[0]["name"] == "AdbDriver.start_app"
    assert api.search_api("滑动", model="generic")[0]["name"] == "AdbDriver.slide"
    assert api.get_api("wait_ambient_lux", model="generic")[0]["matches"] == []
    assert api.search_api("环境光", model="display")[0]["name"] == "HonorEnvironmentCapability.get_mock_ambient_lux"
    assert api.get_api("wait_ambient_lux", model="display")[0]["matches"] == []
    assert api.get_api("lock", model="display", role="aux")[0]["call"] == 'self.devices["角色名"].lock()'


SCENARIO_SLIDES = {
    "DynamicScenarioMixin.swipe",
    "DynamicScenarioMixin.home_slide",
    "DynamicScenarioMixin.hiboard_slide",
    "DynamicScenarioMixin.home_search_slide",
}


@pytest.mark.parametrize("query", ["slide", "滑动"])
def test_dynamic_slide_search_offers_scenarios(query):
    rows = api.search_api(query, model="dynamic")
    assert rows[0]["name"] == "DynamicScenarioMixin.swipe"
    names = {row["name"] for row in rows}
    assert SCENARIO_SLIDES <= names
    assert "AdbDriver.slide" not in names
    assert all(row["call"].startswith("self.device.") and row["summary"]
               for row in rows if row["name"] in SCENARIO_SLIDES)


def test_dynamic_slide_get_offers_summaries_for_each_spelling():
    requests = ["slide", "AdbDriver.slide", "self.device.slide"]
    rows = api.get_api(requests, model="dynamic")
    assert [row["name"] for row in rows] == requests
    for row in rows:
        assert "call" not in row
        assert "error" not in row
        alternatives = row["alternatives"]
        assert {alternative["name"] for alternative in alternatives} == SCENARIO_SLIDES
        assert len(alternatives) == len(SCENARIO_SLIDES)
        assert all(set(alternative) == {"name", "call", "summary"} for alternative in alternatives)
        assert all(alternative["call"].startswith("self.device.") and alternative["summary"]
                   for alternative in alternatives)


def test_manual_trace_uses_switchable_main_device_proxy():
    rows = api.get_api(["TraceCollector.start_trace", "TraceCollector.stop_trace"], model="dynamic")
    assert [row["name"] for row in rows] == [
        "DynamicTraceCollector.start_trace", "DynamicTraceCollector.stop_trace",
    ]
    assert all(row["call"].startswith("self.tracer.") for row in rows)


def test_dynamic_collect_resolves_single_replacement():
    assert [row["name"] for row in api.search_api("collect", model="dynamic")] == [
        "DynamicTraceCollector.collect"
    ]
    rows = api.get_api(["collect", "TraceCollector.collect"], model="dynamic")
    assert len(rows) == 2
    for row in rows:
        assert row["name"] == "DynamicTraceCollector.collect"
        assert row["call"].startswith("self.tracer.collect(")
        assert row["doc"] and row["source"].startswith("src/exfw/models/dynamic/")
        assert "alternatives" not in row


def test_dynamic_trace_state_query_uses_injected_collector():
    row = api.get_api("TraceCollector.is_trace_active", model="dynamic")[0]
    assert row["call"] == "self.tracer.is_trace_active(serial: str) -> bool"
    assert "setup" not in row
    assert api.search_api("is_trace_active", model="dynamic")[0]["call"] == "self.tracer.is_trace_active"


def test_nested_raw_action_query_resolves_to_model_wrapper():
    row = api.get_api("self.device.ui.click", model="dynamic")[0]
    assert row["name"] == "DynamicDevice.click"
    assert row["call"].startswith("self.device.click(")


@pytest.mark.parametrize(("model", "role", "prefix"), [
    ("generic", "main", "self.device"),
    ("dynamic", "aux", 'self.devices["角色名"]'),
    (None, "main", "self.device"),
])
def test_replacements_do_not_affect_other_contexts(model, role, prefix):
    rows = api.get_api(["slide", "AdbDriver.slide", "TraceCollector.collect"], model=model, role=role)
    for row in rows[:2]:
        assert row["name"] == "AdbDriver.slide"
        assert row["call"].startswith(f"{prefix}.slide(")
        assert "alternatives" not in row
    assert rows[2]["name"] == "TraceCollector.collect"
    assert rows[2]["call"].startswith("tracer.collect(")
    assert "AdbDriver.slide" in {
        row["name"] for row in api.search_api("slide", model=model, role=role, limit=12)
    }


def test_no_model_collect_remains_ambiguous():
    row = api.get_api("collect")[0]
    assert row["error"] == "入口重名"
    assert {"TraceCollector.collect", "DynamicTraceCollector.collect"} <= set(row["matches"])


@pytest.mark.parametrize("model", ["generic", "display", "dynamic"])
@pytest.mark.parametrize("role", ["main", "aux"])
@pytest.mark.parametrize(("query", "expected", "binding"), [
    ("处理弹窗", "PopupHandler.handle", "popup_handler"),
    ("等待Activity", "PageWaiter.wait_activity", "page_waiter"),
    ("等待 Activity", "PageWaiter.wait_activity", "page_waiter"),
])
def test_shared_aw_search(model, role, query, expected, binding):
    rows = api.search_api(query, model=model, role=role, limit=1)
    assert [row["name"] for row in rows] == [expected]
    prefix = f"self.{binding}" if model == "dynamic" and role == "main" else binding
    assert rows[0]["call"].startswith(f"{prefix}.")


@pytest.mark.parametrize("model", ["generic", "display", "dynamic"])
@pytest.mark.parametrize(("method", "owner", "binding", "module"), [
    ("wait_activity", "PageWaiter", "page_waiter", "verify"),
    ("wait_ui", "PageWaiter", "page_waiter", "verify"),
    ("wait_template", "PageWaiter", "page_waiter", "verify"),
    ("handle", "PopupHandler", "popup_handler", "popup"),
    ("handle_continuously", "PopupHandler", "popup_handler", "popup"),
])
def test_shared_aw_bindings_and_aux_setup(model, method, owner, binding, module):
    row = api.get_api(method, model=model)[0]
    assert row["name"] == f"{owner}.{method}"
    prefix = f"self.{binding}" if model == "dynamic" else binding
    assert row["call"].startswith(f"{prefix}.{method}(")
    if model == "dynamic":
        assert "setup" not in row
        assert "imports" not in row
    else:
        assert row["setup"] == f"{binding} = {owner}(self.device)"
        assert row["imports"] == [f"from exfw.aw.{module} import {owner}"]
    if owner == "PageWaiter":
        assert all(option in row["call"] for option in ("watcher", "cv", "on_failed"))
        if method == "wait_activity":
            assert "package" in row["call"]

    aux = api.get_api(method, model=model, role="aux")[0]
    device = 'self.devices["角色名"]'
    assert aux["name"] == row["name"]
    assert aux["call"].startswith(f"{binding}.{method}(")
    assert aux["setup"] == f"{binding} = {owner}({device})"
    assert aux["imports"] == [f"from exfw.aw.{module} import {owner}"]
    assert "self.device)" not in aux["setup"]


def test_shared_aw_has_one_public_entry_per_method():
    entries, _, _ = api._context("dynamic")
    old = {"CommonWaiter", "PopupWaiter", "DynamicPopupHandler"}
    assert not any(name.split(".")[0] in old for name in entries)
    for method in ("wait_activity", "wait_ui", "wait_template"):
        assert [name for name in entries if name.endswith(f".{method}")] == [f"PageWaiter.{method}"]


def test_unpublished_helpers_not_in_any_model():
    entries, _, _ = api._context(None)
    assert not {"Keyboard.input_text", "DeviceAgent.act"} & entries.keys()


def test_dynamic_case_cached_aw_properties():
    rows = api.get_api(["DynamicCase.page_waiter", "DynamicCase.popup_handler"], model="dynamic")
    assert [row["name"] for row in rows] == ["DynamicCase.page_waiter", "DynamicCase.popup_handler"]
    assert [row["call"] for row in rows] == ["self.page_waiter -> PageWaiter", "self.popup_handler -> PopupHandler"]


@pytest.mark.parametrize("model", ["generic", "display", "dynamic"])
def test_device_case_does_not_publish_waiter_properties(model):
    rows = api.get_api(["DeviceCase.page_waiter", "DeviceCase.popup_handler"], model=model)
    assert all(row["error"] == "未找到入口" for row in rows)
    if model != "dynamic":
        assert all(row["error"] == "未找到入口" for row in api.get_api(
            ["self.page_waiter", "self.popup_handler", "DynamicCase.page_waiter"], model=model))


def test_dynamic_device_property_uses_the_case_wrapper():
    row = api.get_api("self.device", model="dynamic")[0]
    assert row["name"] == "DynamicCase.device"
    assert row["call"] == "self.device -> DynamicDevice"


def test_models_roles_batch_and_properties():
    assert {m["name"] for m in api.list_models()} >= {"display", "dynamic", "generic"}
    ambiguous = api.get_api("click")[0]
    assert ambiguous["error"] == "入口重名"
    assert {"AdbDriver.click", "DynamicDevice.click"} <= set(ambiguous["matches"])
    rows = api.get_api(["click", "self.device.serial", "click"], model="dynamic")
    assert [r["name"] for r in rows] == ["DynamicDevice.click", "DynamicDevice.serial"]
    assert rows[1]["call"] == "self.device.serial"
    assert all(row["doc"] and row["source"].startswith("src/exfw/") for row in rows)
    aux = api.get_api("click", model="dynamic", role="aux")[0]
    assert aux["name"] == "AdbDriver.click" and aux["call"].startswith('self.devices["角色名"].click(')
    assert all(r["name"].startswith("AdbDriver.") for r in api.search_api("swipe", model="dynamic", role="aux"))
    assert api.search_api("__no_such_api__") == []
    assert api.get_api("__no_such_api__")[0]["matches"] == []


@pytest.mark.parametrize(("function", "args", "kwargs"), [
    (api.search_api, ("",), {}), (api.search_api, ("click",), {"limit": 0}),
    (api.search_api, ("click",), {"limit": 13}),
    (api.search_api, ("click",), {"model": "missing"}),
    (api.get_api, ([],), {}), (api.get_api, (["click"] * 9,), {}),
    (api.get_api, ("click",), {"role": "aux"}),
    (api.get_api, ("click",), {"role": "invalid"}),
])
def test_invalid_requests(function, args, kwargs):
    with pytest.raises(ValueError):
        function(*args, **kwargs)


def test_new_guide_and_live_source(tmp_path, monkeypatch):
    source = tmp_path / "src/exfw/models/probe"
    source.mkdir(parents=True)
    (source / "GUIDE.md").write_text(
        "---\nname: probe\ndescription: 离线新增模型\nbase_class: ProbeCase\n"
        "bindings:\n  ProbeCase: self\nreplace: {}\n---\n", encoding="utf-8")
    aw_source = tmp_path / "src/exfw/aw"
    aw_source.mkdir()
    aw_path = aw_source / "probe.py"
    aw_text = ('raise RuntimeError("禁止导入 AW 源码")\nclass AdbDriver:\n'
               '    __case_api__ = "self.device"\n'
               '    def ping(self):\n        """基础入口。"""\n')
    aw_path.write_text(aw_text, encoding="utf-8")
    path = source / "case.py"
    text = ('raise RuntimeError("禁止导入模型源码")\n'
            'class ProbeCase:\n    def original(self):\n        """原有入口。"""\n')
    path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(api, "ROOT", tmp_path)
    assert [m["name"] for m in api.list_models()] == ["probe"]
    assert api.get_api("fresh", model="probe")[0]["matches"] == []
    text += '    def fresh(self, value: int = 1) -> str:\n        """新增方法。"""\n'
    path.write_text(text, encoding="utf-8")
    row = api.get_api("fresh", model="probe")[0]
    assert row["call"] == "self.fresh(value: int=1) -> str"
    assert row["doc"] == "新增方法。" and row["source"].endswith("case.py:5")
    path.write_text(text.replace("value: int = 1", "value: str = 'new'"), encoding="utf-8")
    assert api.get_api("fresh", model="probe")[0]["call"] == "self.fresh(value: str='new') -> str"
    aw_text += ('\nclass FreshCapability:\n    __case_api__ = "self.device.fresh"\n'
                '    def auto_ping(self):\n        """新声明自动发现。"""\n'
                '\nclass UnmarkedCapability(FreshCapability):\n'
                '    def hidden_ping(self):\n        """未声明的实现方法。"""\n')
    aw_path.write_text(aw_text, encoding="utf-8")
    discovered, hidden = api.get_api(["auto_ping", "hidden_ping"], model="probe")
    assert discovered["name"] == "FreshCapability.auto_ping"
    assert discovered["call"] == "self.device.fresh.auto_ping()"
    assert discovered["doc"] == "新声明自动发现。"
    assert hidden["error"] == "未找到入口" and hidden["matches"] == []

    # 预检应在下次检查直接看到源码签名、模型替换的变化。
    case = "class TestNew(ProbeCase):\n    def test_new(self): self.device.ping()\n"
    assert check_source(case) == []
    aw_path.write_text(aw_text.replace("ping(self)", "ping(self, *, token)"), encoding="utf-8")
    assert "token" in check_source(case)[0]
    guide = source / "GUIDE.md"
    guide.write_text(guide.read_text(encoding="utf-8").replace(
        "replace: {}", "replace:\n  AdbDriver.ping: [ProbeCase.fresh]"), encoding="utf-8")
    assert "self.fresh" in check_source(case)[0]
    assert check_source(case.replace("self.device.ping()", "self.fresh()")) == []


@pytest.mark.parametrize(("original", "replacement"), [
    ("AdbDriver.missing", "ProbeCase.original"),
    ("AdbDriver.ping", "ProbeCase.missing"),
])
def test_stale_replacement_rejected(tmp_path, monkeypatch, original, replacement):
    source = tmp_path / "src/exfw/models/probe"
    source.mkdir(parents=True)
    (source / "GUIDE.md").write_text(
        "---\nname: probe\ndescription: 离线替换检查\nbase_class: ProbeCase\n"
        "bindings:\n  ProbeCase: self\nreplace:\n"
        f"  {original}: [{replacement}]\n---\n", encoding="utf-8")
    (source / "case.py").write_text(
        'raise RuntimeError("禁止导入源码")\n'
        'class ProbeCase:\n    def original(self):\n        """模型入口。"""\n',
        encoding="utf-8")
    aw_source = tmp_path / "src/exfw/aw"
    aw_source.mkdir()
    (aw_source / "probe.py").write_text(
        'raise RuntimeError("禁止导入 AW 源码")\n'
        'class AdbDriver:\n    __case_api__ = "self.device"\n'
        '    def ping(self):\n        """基础入口。"""\n', encoding="utf-8")
    monkeypatch.setattr(api, "ROOT", tmp_path)
    with pytest.raises(ValueError):
        api._context("probe")


def test_inherited_same_name_uses_subclass_signature(tmp_path, monkeypatch):
    source = tmp_path / "src/exfw/models/probe"
    source.mkdir(parents=True)
    aw = tmp_path / "src/exfw/aw"
    aw.mkdir()
    (aw / "probe.py").write_text(
        'class AdbDriver:\n    __case_api__ = "self.device"\n', encoding="utf-8")
    (source / "GUIDE.md").write_text(
        "---\nname: probe\ndescription: 离线继承检查\nbase_class: AlphaCase\n"
        "bindings:\n  ZuluCase: self\n  AlphaCase: self\n---\n", encoding="utf-8")
    (source / "case.py").write_text(
        "class ZuluCase:\n"
        "    def step(self, *, original): pass\n"
        "    def inherited(self, *, token): pass\n"
        "class AlphaCase(ZuluCase):\n"
        "    def step(self, description, *, screenshot=False): pass\n", encoding="utf-8")
    monkeypatch.setattr(api, "ROOT", tmp_path)
    row = api.get_api("self.step", model="probe")[0]
    assert row["name"] == "AlphaCase.step"
    assert row["call"] == "self.step(description, *, screenshot=False)"
    assert api.get_api("inherited", model="probe")[0]["name"] == "ZuluCase.inherited"
    source = ("class TestProbe(AlphaCase):\n"
              "    def test_run(self):\n"
              "        self.step('ready', screenshot=True)\n"
              "        self.inherited(token='valid')\n")
    assert check_source(source) == []
    assert "description" in check_source(source.replace("self.step('ready', screenshot=True)", "self.step()"))[0]
