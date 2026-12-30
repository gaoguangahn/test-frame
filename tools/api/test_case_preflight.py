"""Offline checks of generated source against the real framework API catalog."""

from pathlib import Path
import re
import sys
from textwrap import indent

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from exfw.mcp.api_tools import get_api
from exfw.mcp.case_preflight import check_source


def script(body, base="DynamicCase"):
    return f"class TestFoo({base}):\n    def test_run(self, devices):\n{indent(body, '        ')}\n"


@pytest.mark.parametrize("example", sorted((Path(__file__).resolve().parents[2] / "src/exfw/models").glob("*/examples/*.py")))
def test_model_examples_pass_preflight(example):
    assert check_source(example.read_text(encoding="utf-8"), model=example.parents[1].name) == []


def assert_error(errors, path, *details):
    assert len(errors) == 1
    message = errors[0]
    assert re.search(r"(?<!\d)3(?!\d)", message), message
    assert path in message
    assert all(detail in message for detail in details), message


@pytest.mark.parametrize(("model", "base"), [(None, "DynamicCase"), ("dynamic", "object")])
def test_dynamic_slide_uses_catalog_replacements(model, base):
    errors = check_source(script("self.device.slide(direction=Direction.UP)", base), model=model)
    assert_error(errors, "self.device.slide")
    replacements = get_api("slide", model="dynamic")[0]["alternatives"]
    assert replacements
    assert all(row["name"].rsplit(".", 1)[1] in errors[0] for row in replacements)


def test_generic_slide_is_allowed():
    assert check_source(script(
        "self.device.slide(start=(0, 100), end=(0, 10), times=2)", "GenericCase",
    )) == []


def test_de_duplicated_aw_methods_are_not_unknown():
    assert check_source(script("self.device.display.get_orientation()", "DisplayCase")) == []


@pytest.mark.parametrize("base", ["GenericCase", "DisplayCase", "DynamicCase"])
def test_de_duplicated_capability_keeps_its_signature(base):
    assert_error(check_source(script("self.device.display.get_orientation(point_1000=3)", base)),
                 "self.device.display.get_orientation", "point_1000")


def test_valid_dynamic_arguments_and_swipe_are_allowed():
    assert check_source(script(
        "self.device.click(point=(100, 200))\n"
        "self.device.click(text='Ready')\n"
        "self.device.start_pkg('com.example')\n"
        "self.device.home(method='key')\n"
        "self.device.swipe(direction=Direction.UP, times=2)"
    )) == []


def test_misspelled_click_keyword_is_rejected():
    assert_error(
        check_source(script("self.device.click(point_1000=(100, 200))")),
        "self.device.click", "point_1000",
    )


@pytest.mark.parametrize(("call", "details"), [
    ("self.device.start_pkg()", ("package_name",)),
    ("self.device.click((100, 200))", ()),
    ("self.device.start_pkg('com.one', 'com.two')", ()),
    ("self.device.start_pkg('com.one', package_name='com.two')", ("package_name",)),
])
def test_invalid_required_positional_and_duplicate_arguments(call, details):
    assert_error(check_source(script(call)), call.split("(", 1)[0], *details)


@pytest.mark.parametrize("table", ["self.devices", "devices"])
def test_dynamic_auxiliary_device_keeps_aw_slide(table):
    assert check_source(script(
        f"{table}['aux'].slide(direction=Direction.UP, times=2)"
    )) == []


@pytest.mark.parametrize("call", [
    "self.devices['main'].slide(direction=Direction.UP)",
    "self.devices['main'].click(text='Ready')",
    "self.devices['main'].ui.click(text='Ready')",
    "self.devices['main'].apps.start_pkg('com.example')",
    "self.devices['main'].navigation.home()",
    "self.devices['main'].gestures.slide(direction=Direction.UP)",
    "devices['main'].slide(direction=Direction.UP)",
    "self.device.ui.click(text='Ready')",
    "self.device.apps.start_pkg('com.example')",
    "self.device.navigation.home()",
    "self.device.gestures.slide(direction=Direction.UP)",
    "devices['main'].click(text='Ready')",
    "devices['main'].ui.click(text='Ready')",
])
def test_dynamic_main_raw_paths_use_existing_model_replacements(call):
    errors = check_source(script(call))
    assert len(errors) == 1
    assert "当前模型请改用 self.device." in errors[0]


@pytest.mark.parametrize("table", ["self.devices", "devices"])
def test_main_and_capability_aliases_keep_roles(table):
    errors = check_source(script(
        f"phone = {table}['main']\n"
        "phone.slide()\n"
        "ui = self.device.ui\n"
        "ui.click(text='Ready')\n"
        f"phone = {table}['aux']\n"
        "phone.slide(direction=Direction.UP)\n"
        "phone.ui.click(text='Ready')\n"
        "phone.display.get_orientation()"
    ))
    assert len(errors) == 2
    assert "self.device.swipe" in errors[0]
    assert "self.device.click" in errors[1]


@pytest.mark.parametrize("table", ["self.devices", "devices"])
def test_device_table_aliases_keep_main_and_auxiliary_roles(table):
    errors = check_source(script(
        f"phones = {table}\n"
        "phone = phones['main']\n"
        "phone.ui.click(text='Ready')\n"
        "phones['main'].slide()\n"
        "phones['aux'].slide(direction=Direction.UP)\n"
        "phones['aux'].click(point_1000=(1, 2))\n"
        "phones = custom\n"
        "phones['main'].slide()"
    ))
    assert len(errors) == 3
    assert "self.device.click" in errors[0]
    assert "self.device.swipe" in errors[1]
    assert "point_1000" in errors[2]


@pytest.mark.parametrize("base", ["GenericCase", "DisplayCase"])
def test_other_models_allow_raw_device_actions(base):
    assert check_source(script(
        "self.devices['main'].slide(direction=Direction.UP)\n"
        "self.device.ui.click(text='Ready')", base
    )) == []


def test_unknown_roles_and_objects_are_not_assumed_to_be_main_or_aux():
    assert check_source(script(
        "devices[role].slide()\n"
        "devices[role].click(point_1000=3)\n"
        "client.ui.click(point_1000=3)\n"
        "self.custom.ui.click(point_1000=3)\n"
        "devices = custom\n"
        "devices['main'].slide()"
    )) == []


def test_unknown_device_method_is_rejected():
    assert_error(check_source(script("self.device.fake_method()")), "self.device.fake_method")
    assert_error(check_source(script("devices['main'].fake_method()")), 'devices["main"].fake_method')


def test_aliases_auxiliary_and_reassignment():
    errors = check_source(script(
        "phone: DynamicDevice = self.device\n"
        "phone.slide()\n"
        "phone = devices['other']\n"
        "phone.slide()\n"
        "phone.click(point_1000=(0, 0))\n"
        "phone = other\n"
        "phone.click(point_1000=(0, 0))"
    ))
    assert len(errors) == 2
    assert "self.device.swipe" in errors[0]
    assert "point_1000" in errors[1]


def test_model_import_alias_and_collector_replacement():
    source = "from exfw.models.dynamic import DynamicCase as Base\n" + script(
        "trace = TraceCollector()\ntrace.collect()", base="Base")
    errors = check_source(source)
    assert len(errors) == 1
    assert "self.tracer.collect" in errors[0]


@pytest.mark.parametrize("base", ["DynamicReplayCase", "dynamic.DynamicReplayCase"])
def test_replay_case_is_inferred_and_recovery_signature_checked(base):
    assert check_source(script("self.recovery_step(attempt=1)", base)) == []
    assert_error(check_source(script("self.recovery_step()", base)), "self.recovery_step", "attempt")


def test_replay_import_alias_and_local_subclass():
    source = ("from exfw.models.dynamic import DynamicReplayCase as Replay\n"
              "class Parent(Replay):\n    pass\n")
    assert check_source(source + script("self.recovery_step(1)", "Parent")) == []


def test_plain_dynamic_does_not_gain_replay_methods():
    assert_error(check_source(script("self.recovery_step(1)")), "self.recovery_step", "当前基类")


def test_replay_and_dynamic_mixin_keep_their_actual_self_methods():
    assert check_source(script("self.recovery_step(1)\nself.step('ready')",
                               "DynamicCase, DynamicReplayCase")) == []
    assert_error(check_source(script("self.step('ready')", "DynamicReplayCase")),
                 "self.step", "当前基类")


def test_local_override_is_not_judged_by_another_base_signature():
    source = ("class TestFoo(DynamicCase):\n"
              "    def recovery_step(self, *, custom): pass\n"
              "    def test_run(self): self.recovery_step(custom=True)\n")
    assert check_source(source) == []


def test_dynamic_step_override_keeps_dynamic_signature():
    assert check_source(script("self.step('ready', screenshot=True, custom=True)")) == []
    assert_error(check_source(script("self.step()")), "self.step", "description")


def test_local_step_override_is_not_judged_by_dynamic_signature():
    source = ("class TestFoo(DynamicCase):\n"
              "    def step(self, *, custom): pass\n"
              "    def test_run(self): self.step(custom=True)\n")
    assert check_source(source) == []


def test_generic_base_test_case_and_ambiguous_device_case():
    assert check_source(script("self.test_logger.info('offline')", "BaseTestCase")) == []
    assert "无法识别" in check_source(script("pass", "DeviceCase"))[0]
    assert check_source(script("self.device.get_orientation()", "DeviceCase"), model="display") == []


def test_dynamic_injected_trace_forwarding_uses_actual_signature():
    assert check_source(script("self.tracer.is_trace_active(self.device.serial)")) == []
    assert_error(check_source(script("self.tracer.is_trace_active(point_1000=3)")),
                 "self.tracer.is_trace_active")


def test_properties_waiter_and_unpacked_arguments():
    errors = check_source(script(
        "self.device.serial()\n"
        "self.page_waiter.wait_activity(**options)\n"
        "self.page_waiter.wait_activity(observation_id=42, **options)\n"
        "self.device.start_pkg(*values)"
    ))
    assert len(errors) == 2
    assert "self.device.serial" in errors[0]
    assert "observation_id" in errors[1]


@pytest.mark.parametrize("base", ["GenericCase", "DisplayCase"])
def test_explicit_aw_instances_keep_signatures_and_allow_multiple_devices(base):
    source = script(
        "first = PageWaiter(self.device)\n"
        "second = PageWaiter(devices['aux'])\n"
        "first.wait_ui({'text': 'Ready'})\n"
        "second.wait_activity('MainActivity')\n"
        "handler = PopupHandler(devices['aux'])\n"
        "handler.handle()", base)
    assert check_source(source) == []
    errors = check_source(source.replace("{'text': 'Ready'}", "{'text': 'Ready'}, observation_id=42"))
    assert len(errors) == 1 and "observation_id" in errors[0]


def test_helpers_and_other_objects_are_ignored_and_source_is_not_executed():
    source = "raise RuntimeError('source must not execute')\n" + script(
        "self.my_helper(whatever=True)\n"
        "client.fake_method()\n"
        "other.click(point_1000=(100, 200))"
    )
    assert check_source(source) == []
