"""页面条件逐项检查与同节点联合查询的离线回归。"""

from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from exfw.aw.device.android.capabilities.ui import UiCapability
from exfw.aw.device.errors import InvalidArgumentError
from exfw.models.dynamic.device import DynamicDevice
from exfw.models.dynamic.device.action_stats import ActionStatsRecorder


@pytest.fixture
def capability():
    device = Mock()
    ui = UiCapability(SimpleNamespace(device=device))
    return ui, device


@pytest.mark.parametrize("conditions", [
    {}, {"text": None}, {"text": []}, {"text": None, "resourceId": []},
    {"text": ""}, {"descriptionContains": "  "}, {"text": [""]},
    {"resourceId": [None]}, {"text": ["Ready", ""]}, {"text": 42},
    {"resourceId": {"bad": "type"}}, {"text": ("Ready",)},
])
def test_empty_and_malformed_page_conditions_fail_before_device_calls(capability, conditions):
    ui, device = capability
    with pytest.raises(InvalidArgumentError):
        ui.check_page_elements(**conditions)
    device.assert_not_called()


def test_page_conditions_check_each_field_and_list_item_separately(capability):
    ui, device = capability
    device.return_value.exists.return_value = True
    stats = ActionStatsRecorder()
    dynamic = DynamicDevice(ui, stats)
    assert dynamic.check_page_elements(
        text=["页面标题", "筛选"], textContains="结果", description="返回",
        descriptionContains="导航", resourceId="app:id/list", resourceIdMatches="app:id/.*",
    ) is True
    assert device.call_args_list == [
        call(text="页面标题"), call(text="筛选"), call(textContains="结果"),
        call(description="返回"), call(descriptionContains="导航"),
        call(resourceId="app:id/list"), call(resourceIdMatches="app:id/.*"),
    ]
    assert device.return_value.exists.call_args_list == [call(timeout=0)] * 7
    assert stats.snapshot() == {}


def test_optional_empty_fields_do_not_remove_valid_page_conditions(capability):
    ui, device = capability
    device.return_value.exists.return_value = True
    assert ui.check_page_elements(text=None, description=[], resourceId="app:id/list") is True
    device.assert_called_once_with(resourceId="app:id/list")


def test_page_conditions_stop_on_first_missing_item(capability):
    ui, device = capability
    device.return_value.exists.side_effect = [True, False]
    assert ui.check_page_elements(text=["标题", "筛选"], resourceId="app:id/list") is False
    assert device.call_args_list == [call(text="标题"), call(text="筛选")]


def test_find_elements_combines_attributes_on_the_same_node(capability):
    ui, device = capability
    device.return_value.info_list.return_value = []
    assert ui.find_elements(text="标题", resourceId="app:id/title") == []
    device.assert_called_once_with(text="标题", resourceId="app:id/title")
