"""Offline wait/popup regressions; every device operation is mocked."""

from pathlib import Path
import sys
import time
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from exfw.aw.popup import PopupHandler
from exfw.aw.device import Direction
from exfw.aw.verify import PageWaiter
from exfw.aw.verify.common_verify import CommonWaiter
from exfw.models.dynamic.device import DynamicDevice
from exfw.models.dynamic.device.action_stats import ActionStatsRecorder


WATCHER = [{"text": "Close", "action": {"type": "click"}}]


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = 0.0

        def sleep(self, duration):
            assert duration > 0
            self.now += duration

    clock = Clock()
    monkeypatch.setattr(time, "monotonic", lambda: clock.now)
    monkeypatch.setattr(time, "sleep", clock.sleep)
    return clock


@pytest.fixture
def dynamic():
    driver = Mock()
    stats = ActionStatsRecorder()
    device = DynamicDevice(driver, stats)
    handler = PopupHandler(device)
    handler.popup_detector = Mock()
    handler.popup_detector.detect_watcher.return_value = ("unknown", (-1, -1))
    handler.popup_detector.detect_image.return_value = (None, 0, 0)
    return driver, stats, device, handler


@pytest.mark.parametrize("source", ["watcher", "cv"])
def test_popup_click_counts_once_through_dynamic_device(dynamic, source):
    driver, stats, _, handler = dynamic
    if source == "watcher":
        handler.popup_detector.detect_watcher.return_value = ("click", (12, 34))
    else:
        handler.popup_detector.detect_image.return_value = ([12, 34], 90, 90)

    assert handler.handle(watcher=WATCHER, cv=True) is True

    assert driver.click.call_count == 1
    assert driver.click.call_args.kwargs["point"] == (12, 34)
    assert stats.snapshot() == {"click": 1}
    handler.popup_detector.detect_watcher.assert_called_once_with(
        device=driver.device, watcher=WATCHER
    )
    if source == "watcher":
        driver.screenshot.assert_not_called()
        handler.popup_detector.detect_image.assert_not_called()
    else:
        driver.screenshot.assert_called_once_with()
        handler.popup_detector.detect_image.assert_called_once_with(
            image=driver.screenshot.return_value
        )


def test_back_and_failed_click_do_not_increment_stats(dynamic):
    driver, stats, _, handler = dynamic
    handler.popup_detector.detect_watcher.return_value = ("back", (-1, -1))
    assert handler.handle(watcher=WATCHER) is True
    driver.back.assert_called_once_with()
    assert stats.snapshot() == {}

    handler.popup_detector.detect_watcher.return_value = ("click", (12, 34))
    driver.click.side_effect = RuntimeError("driver click failed")
    with pytest.raises(RuntimeError, match="driver click failed"):
        handler.handle(watcher=WATCHER)
    assert stats.snapshot() == {}


def test_cv_requires_explicit_opt_in(dynamic):
    driver, stats, _, handler = dynamic
    assert handler.handle(watcher=WATCHER) is False
    driver.screenshot.assert_not_called()
    handler.popup_detector.detect_image.assert_not_called()
    assert stats.snapshot() == {}


def test_waiter_handles_every_second_miss_and_stops_at_success(clock):
    driver = Mock()
    driver.check_page_elements.side_effect = [False, False, False, False, True]
    popup = Mock()
    handled_at = []
    popup.handle.side_effect = lambda **_: handled_at.append(clock.now)
    on_failed = Mock()

    assert PageWaiter(driver, popup).wait_ui(
        {"text": "Ready"}, timeout=10, interval=1,
        watcher=WATCHER, cv=True, on_failed=on_failed,
    ) is True

    assert handled_at == [1.0, 3.0]
    assert popup.handle.call_count == 2
    popup.handle.assert_called_with(watcher=WATCHER, cv=True)
    assert on_failed.call_count == 4
    assert driver.check_page_elements.call_count == 5
    assert clock.now == 4.0


def test_already_visible_target_does_not_process_popups(clock):
    driver = Mock()
    driver.check_page_elements.return_value = True
    popup = Mock()
    assert PageWaiter(driver, popup).wait_ui(
        {"text": "Ready"}, watcher=WATCHER, cv=True
    ) is True
    popup.handle.assert_not_called()
    driver.check_page_elements.assert_called_once_with(text="Ready")
    assert clock.now == 0


def test_legacy_common_waiter_callback_runs_on_each_miss(clock):
    driver = Mock()
    driver.check_page_elements.return_value = False
    on_failed = Mock(return_value=True)
    assert CommonWaiter(driver).wait_ui(
        {"text": "Ready"}, timeout=3, interval=1, on_failed=on_failed,
    ) is False
    assert on_failed.call_count == 3
    assert driver.check_page_elements.call_count == 3


def test_activity_and_optional_package_match_exactly(clock):
    driver = Mock()
    driver.top_activity.side_effect = [
        ("com.example.extra", "com.example.Main"),
        ("com.example", "com.example.MainExtra"),
        ("com.example", "com.example.Main"),
    ]
    assert PageWaiter(driver).wait_activity(
        "com.example.Main", package="com.example", timeout=3, interval=1,
    ) is True
    assert driver.top_activity.call_count == 3
    assert clock.now == 2

    driver.top_activity.side_effect = None
    driver.top_activity.return_value = ("different.package", "com.example.Main")
    assert PageWaiter(driver).wait_activity("com.example.Main") is True


def test_continuous_popup_handling_uses_entire_window(clock, dynamic):
    driver, stats, _, handler = dynamic
    handler.popup_detector.detect_watcher.side_effect = [
        ("unknown", (-1, -1)), ("click", (12, 34)),
        ("unknown", (-1, -1)), ("click", (12, 34)),
    ]
    assert handler.handle_continuously(
        watcher=WATCHER, timeout=2, interval=0.5,
    ) == 2
    assert handler.popup_detector.detect_watcher.call_count == 4
    assert driver.click.call_count == 2
    assert stats.snapshot() == {"click": 2}
    assert clock.now == 2


@pytest.mark.parametrize("kwargs", [
    {"timeout": 0}, {"timeout": -1}, {"interval": 0}, {"interval": -1},
])
def test_nonpositive_wait_parameters_are_rejected(kwargs, dynamic):
    driver, _, _, handler = dynamic
    with pytest.raises(ValueError):
        PageWaiter(driver).wait_ui({"text": "Ready"}, **kwargs)
    with pytest.raises(ValueError):
        handler.handle_continuously(watcher=WATCHER, **kwargs)
    driver.check_page_elements.assert_not_called()
    handler.popup_detector.detect_watcher.assert_not_called()


def test_empty_targets_and_missing_template_are_rejected():
    driver = Mock()
    waiter = PageWaiter(driver)
    with pytest.raises(ValueError):
        waiter.wait_ui({})
    with pytest.raises(ValueError):
        waiter.wait_activity("")
    with pytest.raises(ValueError):
        waiter.wait_template("")
    driver.check_page_elements.assert_not_called()
    driver.top_activity.assert_not_called()
    driver.screenshot.assert_not_called()


@pytest.mark.parametrize("judge", [
    {"text": None}, {"text": []}, {"text": None, "resourceId": []},
    {"text": ""}, {"text": "  "}, {"description": [""]},
    {"resourceId": [None]}, {"text": ["Ready", ""]}, {"text": 42},
])
def test_wait_ui_rejects_ineffective_or_malformed_conditions_before_waiting(judge, clock):
    driver, popup, on_failed = Mock(), Mock(), Mock()
    with pytest.raises(ValueError):
        PageWaiter(driver, popup).wait_ui(judge, on_failed=on_failed)
    driver.check_page_elements.assert_not_called()
    popup.handle.assert_not_called()
    on_failed.assert_not_called()
    assert clock.now == 0


def test_wait_ui_preserves_effective_conditions_with_unused_optional_fields(clock, dynamic):
    driver, stats, device, handler = dynamic
    judge = {"text": ["Ready", "Filter"], "description": None, "resourceId": []}
    driver.check_page_elements.return_value = True
    assert PageWaiter(device, handler).wait_ui(judge) is True
    driver.check_page_elements.assert_called_once_with(**judge)
    assert stats.snapshot() == {}
    assert clock.now == 0


@pytest.mark.parametrize(("method", "times"), [("swipe", 1), ("swipe", 3), ("home_slide", 2)])
def test_dynamic_slide_counts_requested_times_only_after_success(dynamic, method, times):
    driver, stats, device, _ = dynamic
    action = getattr(device, method)
    action(direction=Direction.UP, times=times)
    driver.slide.assert_called_once_with(
        start=None, end=None, direction=Direction.UP, steps=10, times=times, interval=1.0,
    )
    assert stats.snapshot() == {method: times}

    driver.slide.side_effect = RuntimeError("slide failed")
    with pytest.raises(RuntimeError, match="slide failed"):
        action(direction=Direction.UP, times=5)
    assert driver.slide.call_count == 2
    assert stats.snapshot() == {method: times}


def test_waiter_callback_slides_and_popup_click_share_main_stats(clock, dynamic):
    driver, stats, device, handler = dynamic
    driver.check_page_elements.side_effect = [False, False, True]
    handler.popup_detector.detect_watcher.return_value = ("click", (12, 34))

    assert PageWaiter(device, handler).wait_ui(
        {"text": "Ready"}, timeout=4, interval=1, watcher=WATCHER,
        on_failed=lambda: device.swipe(direction=Direction.UP, times=2),
    ) is True

    assert driver.check_page_elements.call_count == 3
    assert driver.slide.call_count == 2
    driver.click.assert_called_once()
    assert driver.click.call_args.kwargs["point"] == (12, 34)
    assert stats.snapshot() == {"swipe": 4, "click": 1}
    assert clock.now == 2
