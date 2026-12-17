"""验证新增 Android 能力的输入事件、读回确认和失败处理，不连接手机。"""

from datetime import datetime, timezone
import shlex
from types import SimpleNamespace

import pytest

from exfw.aw.device import Orientation
from exfw.aw.device.errors import InvalidArgumentError, OperationError, ShellCommandError
from framework_tests.test_device_design import phone_driver


@pytest.fixture
def clock(monkeypatch):
    state = SimpleNamespace(now=0.0)

    def sleep(seconds):
        state.now += seconds

    monkeypatch.setattr("exfw.aw.device.android.capabilities.gestures.time.monotonic", lambda: state.now)
    monkeypatch.setattr("exfw.aw.device.android.capabilities.gestures.time.sleep", sleep)
    return state


@pytest.fixture
def backend(phone_driver):
    phone, driver = phone_driver
    state = SimpleNamespace(
        commands=[], settings={
            ("system", "screen_brightness"): "128",
            ("system", "screen_brightness_mode"): "1",
            ("system", "accelerometer_rotation"): "1",
            ("global", "auto_time"): "1",
        }, ignore_settings=False,
        manual_time=True, help_returncode=255, ignore_time=False, deny_time=False,
        rotation=0, ignore_rotation=False, input_dump=None,
        epoch=1_000_000_000,
    )

    def shell2(command, timeout=10):
        state.commands.append(command)
        args = shlex.split(command)
        output, code = "", 0
        if args[0] == "settings":
            action, namespace, key = args[3:6]
            if action == "put" and not state.ignore_settings:
                state.settings[namespace, key] = args[6]
            elif action == "get":
                output = state.settings.get((namespace, key), "null")
        elif command == "cmd time_detector help":
            output = ("Time Detector (time_detector) commands:\n"
                      "  suggest_manual_time --elapsed_realtime --unix_epoch_time"
                      if state.manual_time else "help")
            code = state.help_returncode
        elif command == "cat /proc/uptime":
            output = "1234.5 9876.5"
        elif command.startswith("cmd time_detector suggest_manual_time"):
            if state.deny_time:
                output, code = "Permission denied", 1
            elif not state.ignore_time:
                state.epoch = int(args[args.index("--unix_epoch_time") + 1]) / 1000
        elif command.startswith("date -u -s"):
            if state.deny_time:
                output, code = "Operation not permitted", 1
            elif not state.ignore_time:
                state.epoch = datetime.strptime(args[-1], "%m%d%H%M%Y.%S").replace(tzinfo=timezone.utc).timestamp()
        elif command == "date +%s":
            output = str(int(state.epoch))
        elif command == "dumpsys input":
            output = (state.input_dump if state.input_dump is not None else
                      f"Viewport INTERNAL: displayId=0, orientation={state.rotation}, isActive=[1]")
        elif command.startswith("wm user-rotation lock"):
            if not state.ignore_rotation:
                state.rotation = int(args[-1])
                phone.size = (2000, 1000) if state.rotation % 2 else (1000, 2000)
        return SimpleNamespace(returncode=code, output=output)

    driver.connection.adb.device.shell2 = shell2
    driver.connection.adb.device.shell = lambda command, timeout=10: shell2(command, timeout).output
    return state


class Touch:
    def __init__(self, clock, *, fail_move=False, fail_up=False):
        self.clock = clock
        self.events = []
        self.fail_move, self.fail_up = fail_move, fail_up

    def down(self, x, y):
        self.events.append(("down", (x, y), self.clock.now))

    def move(self, x, y):
        self.events.append(("move", (x, y), self.clock.now))
        if self.fail_move:
            raise RuntimeError("move failed")

    def up(self, x, y):
        self.events.append(("up", (x, y), self.clock.now))
        if self.fail_up:
            raise RuntimeError("up failed")


def test_touch_path_keeps_one_contact_interpolates_and_holds(phone_driver, clock):
    phone, driver = phone_driver
    phone.touch = touch = Touch(clock)
    driver.touch_path([
        ((100, 400), (100, 200), 0.02),
        ((100, 200), (100, 200), 0.03),
        ((100, 200), (100, 400), 0.02),
    ])
    assert [e[0] for e in touch.events].count("down") == 1
    assert [e[0] for e in touch.events].count("up") == 1
    assert touch.events[0] == ("down", (100, 400), 0)
    assert touch.events[1] == ("move", (100, 300), 0.01)
    assert touch.events[-1][:2] == ("up", (100, 400))
    assert touch.events[-1][2] == pytest.approx(0.07)
    assert not any(0.02 < t < 0.05 for _, _, t in touch.events)


@pytest.mark.parametrize("segments", [
    [], [((10, 10), (20, 20), 0)], [((10, 10), (20, 20), float("nan"))],
    [((10, 10), (20, 20), True)], [((-1, 10), (20, 20), 0.1)],
    [((1000, 10), (20, 20), 0.1)],
    [((10, 10), (20, 20), 0.1), ((30, 30), (40, 40), 0.1)],
])
def test_touch_path_validates_whole_path_before_down(phone_driver, clock, segments):
    phone, driver = phone_driver
    phone.touch = touch = Touch(clock)
    with pytest.raises(InvalidArgumentError):
        driver.touch_path(segments)
    assert not touch.events


@pytest.mark.parametrize("fail_up", [False, True])
def test_touch_path_releases_on_failure_without_hiding_original_error(phone_driver, clock, fail_up):
    phone, driver = phone_driver
    phone.touch = touch = Touch(clock, fail_move=True, fail_up=fail_up)
    with pytest.raises(RuntimeError, match="move failed"):
        driver.touch_path([((10, 10), (20, 20), 0.1)])
    assert touch.events[-1][0] == "up"


@pytest.fixture
def gesture_calls(phone_driver, monkeypatch):
    phone, driver = phone_driver
    calls = []
    node = SimpleNamespace(gesture=lambda *args, **kwargs: calls.append((args, kwargs)) or True)
    monkeypatch.setattr(type(phone), "__call__", lambda self, **kwargs: node)
    return calls, node


def test_multi_touch_sends_one_synchronized_gesture(phone_driver, gesture_calls):
    _, driver = phone_driver
    calls, _ = gesture_calls
    driver.multi_touch([((100, 100), (200, 200)), ((300, 100), (200, 300))], duration=0.5)
    assert calls == [(((100, 100), (300, 100), (200, 200), (200, 300)), {"steps": 100})]


def test_pinch_in_and_out_use_opposite_two_finger_paths(phone_driver, gesture_calls):
    _, driver = phone_driver
    calls, _ = gesture_calls
    driver.pinch_in(center=(500, 500), radius=100, percent=80)
    driver.pinch_out(center=(500, 500), radius=100, percent=80)
    assert calls[0][0] == ((400, 500), (600, 500), (480, 500), (520, 500))
    assert calls[1][0] == ((480, 500), (520, 500), (400, 500), (600, 500))
    driver.pinch_out(center=(500, 500), radius=100, percent=100)
    assert calls[2][0] == ((499, 500), (501, 500), (400, 500), (600, 500))


def test_multi_touch_rejects_unsupported_finger_count_and_reports_backend_failure(phone_driver, gesture_calls):
    _, driver = phone_driver
    calls, node = gesture_calls
    with pytest.raises(InvalidArgumentError, match="exactly two"):
        driver.multi_touch([((10, 10), (20, 20))] * 3)
    assert not calls
    node.gesture = lambda *args, **kwargs: False
    with pytest.raises(OperationError):
        driver.multi_touch([((10, 10), (20, 20)), ((30, 30), (40, 40))])


def test_display_settings_read_back_and_do_not_change_other_modes(phone_driver, backend):
    _, driver = phone_driver
    assert driver.get_brightness() == 128
    assert driver.get_auto_brightness() is True
    driver.set_brightness(200)
    assert driver.get_brightness() == 200
    assert driver.get_auto_brightness() is True
    driver.set_auto_brightness(False)
    assert driver.get_auto_brightness() is False


@pytest.mark.parametrize("value", [-1, 256, True, 1.5, "100"])
def test_brightness_rejects_invalid_values_without_writing(phone_driver, backend, value):
    _, driver = phone_driver
    with pytest.raises(InvalidArgumentError):
        driver.set_brightness(value)
    assert not backend.commands


def test_settings_detect_ignored_writes_and_missing_values(phone_driver, backend):
    _, driver = phone_driver
    backend.ignore_settings = True
    with pytest.raises(OperationError, match="did not change"):
        driver.set_brightness(200)
    del backend.settings["system", "screen_brightness"]
    with pytest.raises(OperationError, match="not an integer"):
        driver.get_brightness()


def test_settings_quote_values_and_reject_invalid_keys(phone_driver, backend):
    _, driver = phone_driver
    value = "hello world;$(touch /tmp/noop)"
    driver.settings.put("system", "test_value", value)
    assert driver.settings.get("system", "test_value") == value
    before = list(backend.commands)
    with pytest.raises(InvalidArgumentError):
        driver.settings.get("system", "key;bad")
    assert backend.commands == before


def test_orientation_and_external_size_changes_update_gesture_coordinates(phone_driver, backend):
    phone, driver = phone_driver
    assert driver.get_orientation() is Orientation.NATURAL
    driver.set_orientation(Orientation.LEFT)
    assert (driver.width, driver.height) == (2000, 1000)
    driver.slide(direction="up")
    assert phone.actions[-1] == ("slide", (1000, 650), (1000, 300), 10)
    phone.size = (500, 800)
    driver.slide(direction="up")
    assert phone.actions[-1] == ("slide", (250, 520), (250, 240), 10)
    assert driver.connection.width == 500
    driver.set_auto_rotation(True)
    driver.set_auto_rotation(False)
    assert "wm user-rotation free" in backend.commands
    assert backend.commands.count("wm user-rotation lock 1") == 2
    assert driver.get_auto_rotation() is False


def test_orientation_timeout_is_reported(phone_driver, backend, clock):
    _, driver = phone_driver
    backend.ignore_rotation = True
    with pytest.raises(OperationError, match="did not rotate"):
        driver.set_orientation("left", timeout=0.2)


@pytest.mark.parametrize("rotation,expected", list(enumerate(Orientation)))
def test_orientation_reads_default_display_without_device_info(phone_driver, backend, monkeypatch, rotation, expected):
    phone, driver = phone_driver

    def broken_orientation(self):
        raise RuntimeError("ApplicationSharedMemory not initialized")

    monkeypatch.setattr(type(phone), "orientation", property(broken_orientation), raising=False)
    backend.input_dump = (
        "Viewport INTERNAL: displayId=1, orientation=3, isActive=[0]\n"
        f"Viewport INTERNAL: displayId=0, orientation={rotation}, isActive=[1]\n"
    )
    assert driver.get_orientation() is expected
    assert backend.commands == ["dumpsys input"]


def test_orientation_supports_surface_orientation_output_and_rejects_invalid_data(phone_driver, backend):
    _, driver = phone_driver
    backend.input_dump = "Input Reader State:\n  SurfaceOrientation: 2\n"
    assert driver.get_orientation() is Orientation.UPSIDE_DOWN
    for output in ("Viewport INTERNAL: displayId=1, orientation=1", "SurfaceOrientation: 9", ""):
        backend.input_dump = output
        with pytest.raises(OperationError, match="cannot determine"):
            driver.get_orientation()


def test_uninstall_checks_package_and_backend_result(phone_driver):
    phone, driver = phone_driver
    packages = []
    phone.app_uninstall = lambda package: packages.append(package) or True
    driver.uninstall("com.example")
    assert packages == ["com.example"]
    with pytest.raises(InvalidArgumentError):
        driver.uninstall("")
    phone.app_uninstall = lambda package: False
    with pytest.raises(OperationError):
        driver.uninstall("com.example")


def test_set_datetime_disables_auto_time_sends_device_reference_and_verifies(phone_driver, backend, clock):
    _, driver = phone_driver
    value = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
    driver.set_datetime(value)
    assert "cmd time_detector suggest_manual_time --elapsed_realtime 1234500 --unix_epoch_time 1797422400000" in backend.commands
    assert driver.get_datetime() == value
    assert driver.get_auto_time() is False


@pytest.mark.parametrize("returncode", [0, 255])
def test_datetime_help_uses_content_even_when_android_returns_255(phone_driver, backend, clock, returncode):
    _, driver = phone_driver
    backend.help_returncode = returncode
    value = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
    driver.set_datetime(value)
    assert driver.get_datetime() == value
    assert backend.commands[0] == "cmd time_detector help"


@pytest.mark.parametrize("failure", ["denied", "ignored"])
def test_set_datetime_restores_auto_time_on_failure(phone_driver, backend, clock, failure):
    _, driver = phone_driver
    backend.deny_time = failure == "denied"
    backend.ignore_time = failure == "ignored"
    with pytest.raises((OperationError, ShellCommandError)):
        driver.set_datetime(datetime(2026, 12, 16, 12, tzinfo=timezone.utc))
    assert driver.get_auto_time() is True


def test_set_datetime_checks_support_before_changing_settings(phone_driver, backend):
    _, driver = phone_driver
    backend.manual_time = False
    with pytest.raises(OperationError, match="does not support"):
        driver.set_datetime(datetime(2026, 12, 16, tzinfo=timezone.utc))
    assert backend.commands == ["cmd time_detector help"]
    assert backend.settings["global", "auto_time"] == "1"
    before = list(backend.commands)
    with pytest.raises(InvalidArgumentError):
        driver.set_datetime(datetime(2026, 12, 16))
    assert backend.commands == before


def test_datetime_shell_backend_is_explicit_and_checks_permission(phone_driver, backend, clock):
    _, driver = phone_driver
    value = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
    driver.set_datetime(value, backend="shell")
    assert "date -u -s 121612002026.00" in backend.commands
    assert "cmd time_detector help" not in backend.commands
    assert driver.get_datetime() == value
    backend.deny_time = True
    with pytest.raises(ShellCommandError, match="Operation not permitted"):
        driver.set_datetime(value, backend="shell")


def test_click_diagnostics_and_fallback(caplog):
    """选择器未命中与执行失败分别保留现场，同时验证坐标兜底。"""
    import logging
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from exfw.aw.device.android.capabilities.ui import UiCapability
    from exfw.aw.device.errors import ElementNotFoundError

    device = MagicMock()
    ui = UiCapability(SimpleNamespace(device=device, logger=logging.getLogger("test.ui")))
    device.return_value.wait.return_value = False
    for click in (ui.click, ui.double_click, ui.long_click):
        with pytest.raises(ElementNotFoundError, match="resourceId=.*button"):
            click(resourceId="button")
    ui.click(text="设置", point=(5, 10))
    device.click.assert_called_once_with(5, 10)
    device.return_value.wait.return_value = True
    device.return_value.click.side_effect = ConnectionError("offline")
    with pytest.raises(ConnectionError) as failed:
        ui.click(description="快捷设置")
    assert "快捷设置" in failed.value.__notes__[0]
    with caplog.at_level(logging.DEBUG):
        ui.set_text("private-input")
    assert "private-input" not in caplog.text
