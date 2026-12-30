"""离线验证真正的模型注入、上下文中的动作统计和图像兼容参数。"""

from contextlib import contextmanager
import json
from pathlib import Path
from unittest.mock import Mock, call

import cv2
import numpy as np
import pytest

from exfw.aw.cv.template_match import TemplateMatchCapability
from exfw.aw.device import Direction
from exfw.aw.popup import PopupDetector, PopupHandler, watcher_detector
from exfw.aw.verify import CommonWaiter, PageWaiter
from exfw.models.display import DisplayCase
from exfw.models.dynamic import base_case
from exfw.models.dynamic.device import DynamicDevice
from exfw.models.dynamic.device.recovery import DESKTOP_ACTIVITY, recover_to_desktop
from exfw.models.generic import GenericCase
from exfw.pytest_framework import DeviceCase


@contextmanager
def _dynamic_context(case, request, devices, context):
    inject_devices = contextmanager(case._inject_device_context.__wrapped__)
    inject_model = contextmanager(case._inject_dynamic_model_context.__wrapped__)
    with inject_devices(case, devices), inject_model(
        case, request, None, None, devices["main"], context, Mock(), Mock(), None,
    ):
        yield


def test_dynamic_main_and_result_use_the_same_counter():
    case = base_case.DynamicCase()
    case.current_round = 1
    case.case_artifacts = Mock(case_id="case")
    request = Mock()
    main, aux = Mock(), Mock()
    context = {}
    with _dynamic_context(case, request, {"aux": aux, "main": main}, context):
        assert isinstance(case.device, DynamicDevice)
        assert isinstance(case.popup_handler, PopupHandler)
        assert case.page_waiter.device is case.popup_handler.device is case.device
        assert case.page_waiter.popup_handler is case.popup_handler

        # 用真实 watcher 解析模拟节点。点击必须通过包装设备，不能走原始 u2。
        main.device.return_value.info = {
            "text": "跳过", "bounds": {"left": 10, "top": 20, "right": 30, "bottom": 40},
        }
        case.device.click(text="搜索")
        assert case.popup_handler.handle(watcher=[{"text": "跳过", "action": {"type": "click"}}])
        assert main.click.call_args.kwargs["point"] == (20, 30)
        assert case.popup_handler.handle(watcher=[{"text": "跳过", "action": {"type": "back"}}])
        main.back.assert_called_once_with()
        assert context["action_stats"] == {"click": 2}
        assert not aux.mock_calls

    assert context == {"action_stats": {"click": 2}}


def test_auxiliary_actions_and_waiter_do_not_enter_main_stats():
    case = base_case.DynamicCase()
    case.current_round = 1
    case.case_artifacts = Mock(case_id="case")
    request = Mock()
    main, aux = Mock(), Mock()
    devices, context = {"main": main, "aux": aux}, {}
    with _dynamic_context(case, request, devices, context):
        case.device.swipe(direction=Direction.UP, times=2)
        assert context["action_stats"] == {"swipe": 2}
        case.devices["aux"].click(text="辅助操作")
        devices["aux"].slide(direction=Direction.LEFT, times=3)
        popup = PopupHandler(devices["aux"])
        popup.popup_detector = Mock()
        popup.popup_detector.detect_watcher.return_value = ("click", (12, 34))
        assert popup.handle(watcher=[{"text": "关闭", "action": {"type": "click"}}])
        aux.check_page_elements.return_value = True
        assert PageWaiter(devices["aux"], popup).wait_ui({"text": "Ready"})
        assert aux.click.call_count == 2
        aux.slide.assert_called_once_with(direction=Direction.LEFT, times=3)
        aux.check_page_elements.assert_called_once_with(text="Ready")
        assert case.action_stats.snapshot() == context["action_stats"] == {"swipe": 2}
        main.click.assert_not_called()

    assert context == {"action_stats": {"swipe": 2}}


@pytest.mark.parametrize("activities, recovered", [
    ([DESKTOP_ACTIVITY], True),
    (["other", DESKTOP_ACTIVITY], True),
    (["other", "other"], False),
])
def test_recovery_still_uses_home_when_initial_activity_is_unavailable(monkeypatch, activities, recovered):
    monkeypatch.setattr("exfw.models.dynamic.device.recovery.time.sleep", lambda _: None)
    device = Mock()
    device.top_activity.side_effect = [OSError("无法读取前台应用"), *[("pkg", name) for name in activities]]

    assert recover_to_desktop(device=device) is recovered
    device.stop_app.assert_not_called()
    assert device.method_calls == [call.top_activity()] + [call.home(), call.top_activity()] * len(activities)


def test_flat_popup_detector_loads_common_rules_and_detects_mock_node():
    rule_path = Path(watcher_detector.__file__).with_name("common_watcher.json")
    assert rule_path.parent.name == "popup"
    rules = json.loads(rule_path.read_text(encoding="utf-8"))["rules"]
    detector = PopupDetector()
    assert detector.watcher_detector.common_watchers == rules
    click_rule = next(rule for rule in rules if rule.get("text") and rule["action"]["type"] == "click")
    node = Mock()
    node.exists.return_value = True
    node.info = {
        "text": click_rule["text"],
        "bounds": {"left": 10, "top": 20, "right": 30, "bottom": 40},
    }
    device = Mock(return_value=node)
    assert detector.detect_watcher(device, watcher=[click_rule]) == ("click", (20, 30))
    node.exists.assert_called_once_with(timeout=0)
    device.click.assert_not_called()


@pytest.mark.parametrize("model", [DeviceCase, GenericCase, DisplayCase])
def test_device_cases_choose_their_own_waiters(model):
    case = model()
    inject = contextmanager(model._inject_device_context.__wrapped__)
    main, aux = Mock(), Mock()
    with inject(case, {"left": main, "right": aux}):
        assert not hasattr(case, "page_waiter")
        assert not hasattr(case, "popup_handler")
        left = PageWaiter(case.devices["left"])
        right = PageWaiter(case.devices["right"])
        assert left.popup_handler.device is main
        assert right.popup_handler.device is aux
        assert left.popup_handler is not right.popup_handler
        with pytest.raises(pytest.fail.Exception, match="main"):
            _ = case.device

    with inject(case, {"aux": aux, "main": main}):
        assert case.device is main
    with inject(case, {"only": aux}):
        assert case.device is aux
        assert not main.mock_calls and not aux.mock_calls


def test_dynamic_waiter_is_bound_to_one_execution():
    case = base_case.DynamicCase()
    case.current_round = 1
    case.case_artifacts = Mock(case_id="case")
    main = Mock()
    with _dynamic_context(case, Mock(), {"main": main}, {}):
        first = case.page_waiter
        assert first.popup_handler is case.popup_handler
    with _dynamic_context(case, Mock(), {"main": main}, {}):
        assert case.page_waiter is not first
        assert case.popup_handler is not first.popup_handler
        assert case.page_waiter.device is case.device


@pytest.mark.parametrize(("waiter", "interpolation", "scale"), [
    (PageWaiter, cv2.INTER_AREA, 1.0),
    (CommonWaiter, cv2.INTER_LINEAR, 0.7),
])
def test_template_parameters_remain_compatible(monkeypatch, waiter, interpolation, scale):
    device = Mock()
    image = np.arange(99, dtype=np.uint8).reshape(9, 11)
    device.screenshot.return_value = np.zeros((32, 32, 3), dtype=np.uint8)
    monkeypatch.setattr(cv2, "imread", lambda *_: image)
    match = Mock(return_value=True)
    monkeypatch.setattr(TemplateMatchCapability, "exists", match)
    assert waiter(device).wait_template(__file__, score_threshold=0.81)
    device.screenshot.assert_called_once_with(scale_factor=0.5)
    args = match.call_args.kwargs
    assert args["threshold"] == 0.81 and args["downscale"] == scale
    np.testing.assert_array_equal(args["template"], cv2.resize(image, (5, 4), interpolation=interpolation))
