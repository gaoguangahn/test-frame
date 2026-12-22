"""验证单设备能力和动态场景封装，不连接真实手机。"""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from exfw.aw.device import AdbDriver, Direction
from exfw.aw.device.errors import DeviceUnavailableError, InvalidArgumentError, OperationError, U2ServiceError
from exfw.aw.device.android.backends import uiautomator
from exfw.aw.device.android.profiles import AndroidProfile
from exfw.models.dynamic.action_stats import ActionStatsRecorder
from exfw.models.dynamic.device import DynamicDevice
from exfw.pytest_framework.core.device_session import DeviceSession


class Phone:
    def __init__(self, size=(1000, 2000)):
        self.size = size
        self.actions = []
        self.page = 0
        self.icon_page = 1
        self.missing_icon = False

    def window_size(self):
        return self.size

    def stop_uiautomator(self, wait=True):
        pass

    def swipe(self, x1, y1, x2, y2, *, steps):
        self.actions.append(("slide", (x1, y1), (x2, y2), steps))
        if x1 > x2:
            self.page += 1

    def click(self, x, y):
        self.actions.append(("click", x, y))

    def press(self, key, meta=None):
        self.actions.append(("press", key, meta))
        if key == "home":
            self.page = 0

    def __call__(self, **selector):
        phone = self

        class Node:
            count = 1

            def exists(self, timeout=0):
                return (not phone.missing_icon and phone.page == phone.icon_page
                        and (selector.get("text") == "Demo" or selector.get("description") == "Demo"))

            def wait(self, timeout):
                return self.exists(timeout)

            def click(self):
                phone.actions.append(("icon_click", selector))

        return Node()

    def app_start(self, package, activity=None):
        if activity is None:
            self.actions.append(("start_pkg", package))
        else:
            self.actions.append(("start_activity", package, activity))

    def app_stop(self, package):
        self.actions.append(("stop_app", package))

    def open_notification(self):
        self.actions.append(("notification",))

    def screenshot(self, format):
        return self.image

    def dump_hierarchy(self, compressed=True):
        return '<hierarchy><node package="launcher" long-clickable="true" text="Demo" bounds="[0,0][100,100]"/></hierarchy>'


@pytest.fixture
def phone_driver(monkeypatch):
    phone = Phone()
    adb = SimpleNamespace(
        get_state=lambda: "device",
        shell=lambda cmd, timeout=10: "mCurrentFocus=Window{123 u0 com.example/.Main}",
    )
    monkeypatch.setattr("exfw.aw.device.android.backends.uiautomator.u2.connect", lambda serial: phone)
    monkeypatch.setattr("exfw.aw.device.android.backends.adb.adbutils.adb.device", lambda serial: adb)
    monkeypatch.setattr("exfw.aw.device.android.capabilities.gestures.time.sleep", lambda seconds: None)
    return phone, AdbDriver("SN", model="MODEL")


@pytest.mark.parametrize("direction,start,end", [
    (Direction.LEFT, (850, 1000), (150, 1000)),
    (Direction.RIGHT, (150, 1000), (850, 1000)),
    (Direction.UP, (500, 1300), (500, 600)),
    (Direction.DOWN, (500, 800), (500, 1600)),
    (Direction.DOWN_SLIGHT, (500, 800), (500, 1000)),
])
def test_slide_preserves_coordinates_steps_repetitions_and_interval(phone_driver, monkeypatch, direction, start, end):
    phone, driver = phone_driver
    sleeps = []
    monkeypatch.setattr("exfw.aw.device.android.capabilities.gestures.time.sleep", sleeps.append)
    driver.slide(direction=direction, steps=8, times=3, interval=0.4)
    assert phone.actions == [("slide", start, end, 8)] * 3
    assert sleeps == [0.4, 0.4]


def test_slide_explicit_points(phone_driver):
    phone, driver = phone_driver
    driver.slide(start=(1, 2), end=(3, 4))
    assert phone.actions == [("slide", (1, 2), (3, 4), 10)]


@pytest.mark.parametrize("arguments", [
    {"times": 0}, {"direction": "invalid"}, {"start": (1,), "end": (2, 3)},
])
def test_slide_invalid_arguments_do_not_execute(phone_driver, arguments):
    phone, driver = phone_driver
    with pytest.raises(InvalidArgumentError):
        driver.slide(**arguments)
    assert not phone.actions


def test_dynamic_scenarios_keep_separate_statistics(phone_driver):
    phone, driver = phone_driver
    updates = []
    stats = ActionStatsRecorder(on_change=updates.append)
    device = DynamicDevice(driver, stats)
    device.swipe(direction=Direction.UP, times=3)
    device.home_slide(direction=Direction.LEFT, times=2)
    device.hiboard_slide(direction=Direction.RIGHT)
    device.home_search_slide()
    device.home(method="key")
    device.home(method="swipe")
    device.click(point=(20, 30))
    device.start_pkg("com.example")
    device.open_control()
    device.open_notification()
    assert stats.snapshot() == {
        "swipe": 3, "home_slide": 2, "hiboard_slide": 1, "home_search_slide": 1,
        "home": 1, "click": 1, "start_pkg": 1, "open_control": 1, "open_notification": 1,
    }
    assert updates[-1] == stats.snapshot()
    assert ("slide", (500, 1999), (500, 1200), 15) in phone.actions
    # 通用 slide 和现有动态用例的 _slide 均没有场景计数。
    before = stats.snapshot()
    driver.slide(direction=Direction.UP)
    device._slide(direction=Direction.UP)
    device.slide(direction=Direction.DOWN)
    assert stats.snapshot() == before
    assert "click" not in vars(driver)


def test_failed_dynamic_action_is_not_counted(phone_driver):
    phone, driver = phone_driver
    device = DynamicDevice(driver, ActionStatsRecorder())
    with pytest.raises(OperationError):
        device.click(text="Missing")
    with pytest.raises(InvalidArgumentError):
        device.swipe(direction=Direction.UP, times=0)
    assert not phone.actions
    assert device.action_stats.snapshot() == {}


def test_aw_can_launch_by_icon_without_a_model(phone_driver):
    phone, driver = phone_driver
    driver.start_app("Demo", max_pages=3)
    assert [action[0] for action in phone.actions] == ["press", "press", "slide", "icon_click"]


def test_icon_launch_keeps_internal_page_slide_count(phone_driver):
    phone, driver = phone_driver
    device = DynamicDevice(driver, ActionStatsRecorder())
    device.start_app("Demo", max_pages=2)
    assert device.action_stats.snapshot() == {"home_slide": 1, "start_app": 1}
    assert [action[0] for action in phone.actions] == ["press", "press", "slide", "icon_click"]
    assert device.find_page_icons("launcher") == {"Demo": (50, 50)}


@pytest.mark.parametrize("max_pages", [1, 2, 4])
def test_failed_icon_launch_preserves_successful_internal_slides(phone_driver, max_pages):
    phone, driver = phone_driver
    phone.missing_icon = True
    device = DynamicDevice(driver, ActionStatsRecorder())
    with pytest.raises(OperationError):
        device.start_app("Demo", max_pages=max_pages)
    assert phone.page == max_pages - 1
    expected = {"home_slide": max_pages - 1} if max_pages > 1 else {}
    assert device.action_stats.snapshot() == expected


def test_same_driver_is_not_modified_and_case_statistics_are_isolated(phone_driver):
    phone, driver = phone_driver
    before = vars(driver).copy()
    first = DynamicDevice(driver, ActionStatsRecorder())
    second = DynamicDevice(driver, ActionStatsRecorder())
    first.click(point=(1, 2))
    second.home_slide(direction=Direction.LEFT, times=2)
    driver.click(point=(3, 4))
    assert first.action_stats.snapshot() == {"click": 1}
    assert second.action_stats.snapshot() == {"home_slide": 2}
    assert vars(driver) == before


def test_stop_app_requires_explicit_package_and_does_not_query_current_app(phone_driver, monkeypatch):
    phone, driver = phone_driver
    monkeypatch.setattr(driver.system, "top_activity", lambda: pytest.fail("must not query current app"))
    with pytest.raises(TypeError):
        driver.stop_app()
    with pytest.raises(TypeError):
        driver.apps.stop_app()
    driver.stop_app("com.other")
    driver.apps.stop_app("com.hihonor.android.launcher")
    assert phone.actions == [("stop_app", "com.other"), ("stop_app", "com.hihonor.android.launcher")]


@pytest.mark.parametrize("activity", [".MainActivity", "com.example.MainActivity"])
def test_start_activity_uses_the_explicit_component(phone_driver, activity):
    phone, driver = phone_driver
    driver.start_activity("com.example", activity)
    dynamic = DynamicDevice(driver, ActionStatsRecorder())
    dynamic.start_activity(package_name="com.example", activity=activity)
    assert phone.actions == [("start_activity", "com.example", activity)] * 2


@pytest.mark.parametrize("value", [None, "", "   ", 42])
def test_application_operations_reject_empty_or_non_string_names(phone_driver, value):
    phone, driver = phone_driver
    for operation in [
        lambda: driver.start_pkg(value),
        lambda: driver.start_activity(value, ".MainActivity"),
        lambda: driver.start_activity("com.example", value),
        lambda: driver.stop_app(value),
    ]:
        with pytest.raises(InvalidArgumentError):
            operation()
    assert phone.actions == []


def test_reconnect_updates_handles_visible_to_dynamic_device(phone_driver, monkeypatch):
    phone, driver = phone_driver
    device = DynamicDevice(driver, ActionStatsRecorder())
    replacement = Phone(size=(800, 1600))
    monkeypatch.setattr("exfw.aw.device.android.backends.uiautomator.u2.connect", lambda serial: replacement)
    driver.reconnect()
    assert device.device is replacement
    assert (device.width, device.height) == (800, 1600)
    device.home_slide(direction=Direction.LEFT)
    assert replacement.actions == [("slide", (680, 800), (120, 800), 10)]
    assert not phone.actions


def test_single_device_connection_only_checks_adb_and_uiautomator(monkeypatch):
    adb = Mock()
    adb.get_state.return_value = "device"
    phone = Mock()
    phone.window_size.return_value = (1000, 2000)
    monkeypatch.setattr("exfw.aw.device.android.backends.adb.adbutils.adb.device", lambda serial: adb)
    monkeypatch.setattr(uiautomator.u2, "connect", lambda serial: phone)

    driver = AdbDriver.connect("SN", model="MODEL")
    driver.close()
    driver.close()

    assert [call[0] for call in adb.mock_calls] == ["get_state"]
    phone.dump_hierarchy.assert_called_once_with(compressed=False)
    phone.stop_uiautomator.assert_called_once_with(wait=False)


@pytest.mark.parametrize("error_type", [
    uiautomator.HTTPError,
    uiautomator.LaunchUiAutomationError,
    uiautomator.UiAutomationNotConnectedError,
])
def test_uiautomator_retries_after_slow_start_without_cleaning_processes(monkeypatch, error_type):
    # 模拟首次调用超过原实现的总预算，第二次仍应有完整的连接机会。
    clock = [0]
    monkeypatch.setattr(uiautomator.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(uiautomator.time, "sleep", lambda seconds: None)
    phone = Mock()
    failure = Mock()
    failure.dump_hierarchy.side_effect = error_type("first attempt")
    adb = Mock()

    def connect(serial):
        if clock[0] == 0:
            clock[0] = 31
            return failure
        return phone

    monkeypatch.setattr(uiautomator.u2, "connect", connect)
    backend = uiautomator.UiAutomatorBackend("SN", adb, Mock())
    assert backend.device is phone
    assert not adb.mock_calls
    failure.stop_uiautomator.assert_called_once_with(wait=False)
    phone.dump_hierarchy.assert_called_once_with(compressed=False)
    backend.close()


def test_uiautomator_cleans_only_matching_processes_after_registration_conflict(monkeypatch):
    adb = Mock()
    phone = Mock()
    initial = "PID ARGS\n10 app_process / com.wetest.uia2.Main -p 9008\n11 app_process / com.example.Main"
    adb.shell_checked.side_effect = [initial, initial, initial, "", "11 app_process / com.example.Main"]
    connect = Mock(side_effect=[uiautomator.AccessibilityServiceAlreadyRegisteredError("already registered"), phone])
    monkeypatch.setattr(uiautomator.u2, "connect", connect)
    monkeypatch.setattr(uiautomator.time, "sleep", lambda seconds: None)

    backend = uiautomator.UiAutomatorBackend("SN", adb, Mock())
    assert backend.device is phone
    assert connect.call_count == 2
    assert [call.args[0] for call in adb.shell_checked.call_args_list] == [
        "ps -A -o PID,ARGS", "ps -A -o PID,ARGS", "ps -A -o PID,ARGS",
        "if [ -d /proc/10 ]; then kill -9 10; fi", "ps -A -o PID,ARGS",
    ]
    backend.close()


def test_uiautomator_preserves_original_error_when_conflict_cleanup_fails(monkeypatch):
    adb = Mock()
    adb.shell_checked.side_effect = RuntimeError("permission denied")
    conflict = uiautomator.AccessibilityServiceAlreadyRegisteredError("already registered")
    monkeypatch.setattr(uiautomator.u2, "connect", Mock(side_effect=conflict))

    with pytest.raises(U2ServiceError, match="already registered.*permission denied") as caught:
        uiautomator.UiAutomatorBackend("SN", adb, Mock())

    assert caught.value.__cause__ is conflict


@pytest.mark.parametrize("state", ["offline", "unauthorized"])
def test_unavailable_device_fails_before_opening_uiautomator(phone_driver, monkeypatch, state):
    monkeypatch.setattr("exfw.aw.device.android.backends.adb.adbutils.adb.device", lambda serial: SimpleNamespace(get_state=lambda: state))
    monkeypatch.setattr("exfw.aw.device.android.backends.uiautomator.u2.connect", lambda serial: pytest.fail("must not connect"))
    with pytest.raises(ConnectionError, match=state):
        AdbDriver.connect("SN")


def test_close_releases_owned_recording_and_is_idempotent(phone_driver, monkeypatch, tmp_path):
    phone, driver = phone_driver

    class Recording:
        def __init__(self, cmd, stdout, **kwargs):
            self.returncode = None
            self.interrupted = 0
            self.path = Path(cmd[cmd.index("--record") + 1])
            self.path.write_bytes(b"video")
            read_fd, write_fd = os.pipe()
            self.stdout = os.fdopen(read_fd, "rb")
            self._writer = os.fdopen(write_fd, "wb", buffering=0)
            self._writer.write(b"INFO: Recording started\n")

        def poll(self):
            return self.returncode

        def terminate(self):
            pytest.fail("recording must stop gracefully")

        def wait(self, timeout):
            self.returncode = 0
            self._writer.write(b"INFO: Recording complete\n")
            self._writer.close()
            return 0

    monkeypatch.setattr("exfw.aw.device.android.capabilities.screen.subprocess.Popen", Recording)
    monkeypatch.setattr(driver.screen, "_interrupt", lambda process, timeout: setattr(process, "interrupted", process.interrupted + 1))
    monkeypatch.setattr(driver.connection.adb, "shell_checked", lambda *args: pytest.fail("ordinary close must not clean phone services"))
    recording = driver.start_snap(str(tmp_path / "screen.mp4"))
    assert recording in driver.screen._recordings
    driver.close()
    driver.close()
    assert recording.interrupted == 1
    assert driver.screen._recordings == {}
    assert not (tmp_path / "screen.mp4.log").exists()
    with pytest.raises(DeviceUnavailableError):
        _ = driver.device


def test_adb_command_targets_the_connected_serial(phone_driver, monkeypatch):
    phone, driver = phone_driver
    commands = []
    monkeypatch.setattr("exfw.aw.device.android.backends.adb.subprocess.run", lambda cmd, **kwargs: commands.append(cmd) or SimpleNamespace(stdout="ok", stderr=""))
    assert driver.adb_cmd("shell echo ok") == "ok"
    assert driver.adb_cmd("adb -s SN reboot") == "ok"
    assert commands == [["adb", "-s", "SN", "shell", "echo", "ok"], ["adb", "-s", "SN", "reboot"]]
    with pytest.raises(InvalidArgumentError):
        driver.adb_cmd("adb -s OTHER reboot")


def test_session_reuses_serial_and_releases_each_owned_driver(monkeypatch):
    opened, closed = [], []

    def connect(serial, **kwargs):
        opened.append(serial)
        assert set(kwargs) == {"model", "logger"}
        return SimpleNamespace(close=lambda: closed.append(serial))

    monkeypatch.setattr(AdbDriver, "connect", staticmethod(connect))
    session = DeviceSession()
    first = session.connect("A", name="main")
    assert session.connect("A", name="alias") is first
    session.connect("B", name="assistant")
    session.close()
    session.close()
    assert opened == ["A", "B"]
    assert closed == ["A", "B"]


def test_session_continues_closing_after_one_device_fails(monkeypatch):
    closed = []

    def close(serial):
        closed.append(serial)
        if serial == "A":
            raise RuntimeError("release failed")

    monkeypatch.setattr(AdbDriver, "connect", staticmethod(lambda serial, **kwargs: SimpleNamespace(close=lambda: close(serial))))
    session = DeviceSession()
    session.connect("A")
    session.connect("B")
    session.close()
    assert closed == ["A", "B"]


def test_keyboard_resources_reuse_but_bind_current_case_device(phone_driver, monkeypatch, tmp_path):
    from exfw.models.dynamic.dynamic_pytest.fixtures.keyboard import keyboard_factory

    class Keyboard:
        def __init__(self, driver, resources_dir):
            self.driver = driver

        def init_by_model(self, model):
            pass

    monkeypatch.setattr("exfw.models.dynamic.dynamic_pytest.fixtures.keyboard.Keyboard", Keyboard)
    phone, driver = phone_driver
    first = DynamicDevice(driver, ActionStatsRecorder())
    second = DynamicDevice(driver, ActionStatsRecorder())
    factory = keyboard_factory.__wrapped__(SimpleNamespace(config=SimpleNamespace(stash={})), tmp_path)
    assistant = factory(first)
    assert factory(second) is assistant
    assistant.driver.click(point=(1, 2))
    assert first.action_stats.snapshot() == {}
    assert second.action_stats.snapshot() == {"click": 1}


def test_capabilities_share_connection_and_raw_driver_has_no_scenario_aliases(phone_driver):
    phone, driver = phone_driver
    assert AdbDriver.__bases__ == (object,)
    for name in ["ui", "gestures", "navigation", "apps", "files", "screen", "system"]:
        assert getattr(driver, name).connection is driver.connection
    assert driver.navigation.ui is driver.ui
    assert driver.navigation.gestures is driver.gestures
    assert not hasattr(driver.apps, "system")
    for name in ["swipe", "_slide", "home_slide", "hiboard_slide", "home_search_slide", "find_page_icons", "templates", "locate_template", "template_exists"]:
        assert not hasattr(driver, name)
    device = DynamicDevice(driver, ActionStatsRecorder())
    assert device.files is driver.files
    assert device.top_activity() == ("com.example", "com.example.Main")


def test_profile_controls_navigation_but_does_not_restrict_explicit_stop(phone_driver):
    phone, driver = phone_driver
    profile = AndroidProfile(launcher_packages=("com.example",), control_x_ratio=0.6, panel_end_ratio=0.2)
    device = AdbDriver("SN", model="MODEL", profile=profile)
    device.open_control()
    assert phone.actions == [("slide", (600, 0), (600, 400), 10)]
    device.stop_app("com.example")
    assert phone.actions[-1] == ("stop_app", "com.example")


def test_file_capability_uses_the_shared_adb_backend(phone_driver, monkeypatch):
    phone, driver = phone_driver
    transfers = []
    monkeypatch.setattr(driver.connection.adb, "push", lambda local, remote: transfers.append(("push", local, remote)))
    monkeypatch.setattr(driver.connection.adb, "pull", lambda remote, local: transfers.append(("pull", remote, local)))
    driver.push_file("local.txt", "/data/local/tmp/remote.txt")
    driver.files.pull_file("/data/local/tmp/remote.txt", "copy.txt")
    assert transfers == [("push", "local.txt", "/data/local/tmp/remote.txt"),
                         ("pull", "/data/local/tmp/remote.txt", "copy.txt")]


def test_runtime_resources_are_in_the_android_package(phone_driver):
    phone, driver = phone_driver
    scrcpy = Path(driver.screen.scrcpy_path)
    assert scrcpy.is_file()
    assert scrcpy.parent.parent.parent.name == "android"
    assert (scrcpy.parent.parent / "honor" / "thermalTest").is_file()


def test_dynamic_case_fixture_preserves_existing_calls_and_saves_per_case_statistics(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    project = tmp_path / "project.yaml"
    project.write_text("execution: {output_dir: out, name: device-test}\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text('''
from types import SimpleNamespace
import pytest
pytest_plugins = ["exfw.pytest_framework.plugin", "exfw.models.dynamic.dynamic_pytest.plugin"]

class Driver:
    serial = "SN"
    model = "MODEL"
    def click(self, **kwargs): pass
    def slide(self, **kwargs): pass
    def home(self, method="key"): pass

@pytest.fixture(scope="session")
def devices(): return {"main": Driver()}
@pytest.fixture(scope="session", autouse=True)
def dynamic_main_device_info(): pass
@pytest.fixture(scope="session")
def dynamic_capture_service():
    return SimpleNamespace(create_tracer=lambda **kwargs: "trace")
@pytest.fixture(autouse=True)
def dynamic_case_capture(): pass
@pytest.fixture(autouse=True)
def dynamic_pre_case_recovery(): pass
''', encoding="utf-8")
    case = tmp_path / "test_case.py"
    case.write_text('''
from exfw.aw.device import Direction
from exfw.models.dynamic import DynamicCase
from exfw.models.dynamic.device import DynamicDevice
import sys

class TestScenario(DynamicCase):
    def test_first(self):
        assert not hasattr(DynamicCase, "ai")
        assert not any(name.startswith("exfw.aw.ai") for name in sys.modules)
        assert isinstance(self.device, DynamicDevice)
        self.device.click(point=(1, 2))
        self.device.swipe(direction=Direction.UP, times=2)
        assert self.action_stats.snapshot() == {"click": 1, "swipe": 2}

    def test_second(self):
        assert self.action_stats.snapshot() == {}
        self.device.home()
        self.device.home(method="swipe")
        assert self.action_stats.snapshot() == {"home": 1}
''', encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", str(case), "-q", "-p", "no:cacheprovider",
         "--project-config", str(project)],
        cwd=tmp_path, text=True, encoding="utf-8", errors="replace",
        capture_output=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    session = json.loads((tmp_path / "out/device-test/session_result.json").read_text(encoding="utf-8"))
    assert [case["extensions"]["dynamic_model"]["action_stats"]
            for case in session["rounds"][0]["cases"]] == [{"click": 1, "swipe": 2}, {"home": 1}]
