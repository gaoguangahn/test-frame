"""环境单步操作、日志新鲜度和显示模型生命周期验证；不连接真实手机。"""

from pathlib import Path
import shlex
import subprocess
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

from exfw.aw.device.android.capabilities.honor_environment import HonorEnvironmentCapability
from exfw.aw.device.android.capabilities.apps import AppsCapability
from exfw.aw.device.android.profiles import AndroidProfile
from exfw.aw.device.android.profiles.honor import HonorProfile
from exfw.aw.device.errors import DeviceUnavailableError, InvalidArgumentError, OperationError, ShellCommandError
from exfw.models.display.analyse import parse_display_line
from exfw.models.display.capture import DisplayLogs
from exfw.models.display.device import DisplayScenarios
from exfw.models.display.preset import DisplayConfig


class RemotePhone:
    def __init__(self, profile=None):
        self.files = {}
        self.commands = []
        self.fail = None
        self.connection = SimpleNamespace(profile=profile or HonorProfile(), adb=self)

    def shell_checked(self, command, timeout=10):
        self.commands.append(command)
        if self.fail is not None and self.fail(command):
            raise ShellCommandError("device rejected command")
        args = shlex.split(command)
        if args[0] == "if":
            return "file" if args[3] in self.files else "missing"
        if args[0] == "cp":
            self.files[args[-1]] = self.files[args[-2]]
        elif args[0] == "rm":
            self.files.pop(args[-1], None)
        elif args[0] == "printf":
            self.files[args[-1]] = (args[2] + "\n").encode()
        elif args[0] == "cat":
            if ">" in args:
                self.files[args[-1]] = self.files[args[1]]
            else:
                return self.files[args[1]].decode().rstrip()
        elif args[:2] == ["test", "-x"] and args[-1] not in self.files:
            raise ShellCommandError("tool unavailable")
        elif args[:2] == ["ls", "-1"]:
            return "\n".join(Path(path).name for path in self.files if path.startswith(args[-1] + "/"))
        return ""

    def push(self, local, remote):
        self.files[remote] = Path(local).read_bytes()

    def push_file(self, local, remote):
        self.push(local, remote)

    def pull_file(self, remote, local):
        Path(local).write_bytes(self.files[remote])


def test_lux_write_creates_file_and_does_not_run_extra_commands():
    phone = RemotePhone()
    environment = HonorEnvironmentCapability(phone.connection)
    environment.set_mock_ambient_lux(500)
    assert phone.files == {"/data/log/Lux": b"500\n"}
    assert len(phone.commands) == 1
    assert phone.commands[0].startswith("printf ")
    assert environment.get_mock_ambient_lux() == 500
    environment.set_mock_ambient_lux(2500)
    assert phone.files == {"/data/log/Lux": b"2500\n"}
    assert [shlex.split(command)[0] for command in phone.commands] == ["printf", "cat", "printf"]


@pytest.mark.parametrize("lux", [-1, float("nan"), float("inf"), True, "500"])
def test_invalid_lux_cannot_reach_device(lux):
    phone = RemotePhone()
    with pytest.raises(InvalidArgumentError):
        HonorEnvironmentCapability(phone.connection).set_mock_ambient_lux(lux)
    assert not phone.commands


def test_failed_lux_write_propagates_without_implicit_restore():
    phone = RemotePhone()
    phone.files["/data/log/Lux"] = b"100\n"
    phone.fail = lambda command: command.startswith("printf")
    with pytest.raises(ShellCommandError):
        HonorEnvironmentCapability(phone.connection).set_mock_ambient_lux(500)
    assert len(phone.commands) == 1
    assert not any(command.startswith(("cp ", "rm ")) for command in phone.commands)


def test_unsupported_environment_profile_does_not_execute():
    phone = RemotePhone(AndroidProfile())
    with pytest.raises(OperationError, match="HonorProfile"):
        HonorEnvironmentCapability(phone.connection).set_mock_ambient_lux(500)
    assert not phone.commands


def test_thermal_push_and_execution_do_not_prepare_or_restore_environment(tmp_path):
    phone = RemotePhone()
    environment = HonorEnvironmentCapability(phone.connection)
    source = tmp_path / "thermalTest"
    source.write_bytes(b"new tool")
    phone.files["/system/bin/thermalTest"] = b"original tool"
    environment.push_thermal_test(source)
    assert phone.files == {"/system/bin/thermalTest": b"new tool"}
    assert not phone.commands
    environment.set_mock_temperatures({29: 25000, 28: 37000})
    environment.set_mock_temperatures({29: 40000})
    assert phone.commands == [
        "/system/bin/thermalTest 29 25000 28 37000",
        "/system/bin/thermalTest 29 40000",
    ]


def test_default_thermal_resource_can_be_pushed_without_setting_permissions():
    phone = RemotePhone()
    HonorEnvironmentCapability(phone.connection).push_thermal_test()
    assert phone.files["/system/bin/thermalTest"].startswith(b"\x7fELF")
    assert not phone.commands


def test_display_parser_separates_algorithm_lux_and_display_modes():
    samples = parse_display_line("setDisplayBrightness. {0.7, 7.86e2, ignored}")
    assert [(s.kind, s.value) for s in samples] == [("brightness", 786)]
    assert parse_display_line("sensors-hal: ambient_light_event: lux = 500") == []
    assert parse_display_line("HwAmbientLuxFilterAlgo: mAmbientLux=500")[0].value == 500
    assert parse_display_line("Other: MODE_IMAGE") == []
    assert parse_display_line("DE H =DE MODE_IMAGE")[0].value == "MODE_IMAGE"


@pytest.fixture
def logs(tmp_path, monkeypatch):
    calls = []

    class Runner:
        def __init__(self, path, command, name, logger):
            self.path = Path(path)
            self.running = False
            calls.append(command)

        def start(self):
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_bytes(b"")
            self.running = True

        def stop(self):
            self.running = False

        def is_running(self):
            return self.running

    monkeypatch.setattr("exfw.models.display.capture.logcat.CmdRunner", Runner)
    observer = DisplayLogs("SN", tmp_path)
    observer.start()
    yield observer, calls
    observer.stop()


def append_log(logs, text):
    with logs.path.open("ab") as stream:
        stream.write(text.encode("utf-8"))


def test_log_sampling_ignores_old_values_and_incomplete_lines(logs):
    observer, calls = logs
    append_log(observer, "setDisplayBrightness. {0.7, 800}\n")
    mark = observer.mark()
    append_log(observer, "中文 setDisplayBrightness. {0.4, 460}")
    assert observer.read_samples(since=mark) == []
    append_log(observer, "\n")
    assert observer.wait_brightness(460, tolerance=0, stable_for=0, since=mark).value == 460
    assert calls[0][0:3] == ["adb", "-s", "SN"]
    observer.stop()
    assert [sample.value for sample in observer.read_samples()] == [800, 460]


def test_brightness_wait_times_out_without_fresh_sample_and_handles_changes(logs, monkeypatch):
    observer, _ = logs
    append_log(observer, "setDisplayBrightness. {0.7, 800}\n")
    state = SimpleNamespace(now=0.0, writes=True)

    def sleep(seconds):
        state.now += seconds
        if state.writes:
            value = 400 if state.now < 0.3 else 460
            append_log(observer, f"setDisplayBrightness. {{0.4, {value}}}\n")

    monkeypatch.setattr("exfw.models.display.capture.logcat.time.monotonic", lambda: state.now)
    monkeypatch.setattr("exfw.models.display.capture.logcat.time.sleep", sleep)
    sample = observer.wait_brightness(460, tolerance=0, stable_for=0.3, timeout=1)
    assert sample.value == 460 and state.now >= 0.6
    state.writes = False
    with pytest.raises(OperationError, match="timed out"):
        observer.wait_brightness(460, stable_for=0, timeout=0.2)


def test_mode_and_ambient_wait_consume_only_after_mark(logs):
    observer, _ = logs
    mark = observer.mark()
    append_log(observer, "HwAmbientLuxFilterAlgo: mAmbientLux=500\nDE H =DE MODE_IMAGE\n")
    assert observer.wait_ambient_lux(500, since=mark).value == 500
    assert observer.wait_mode("MODE_IMAGE", since=mark).value == "MODE_IMAGE"


def test_mark_inside_incomplete_line_does_not_accept_old_record(logs):
    observer, _ = logs
    append_log(observer, "old ")
    mark = observer.mark()
    append_log(observer, "setDisplayBrightness. {0.7, 800}\nsetDisplayBrightness. {0.4, 460}\n")
    assert [sample.value for sample in observer.read_samples(since=mark)] == [460]


def test_xml_context_restores_exact_bytes_and_preserves_unrelated_parameters():
    phone = RemotePhone()
    path = "/product_h/etc/xml/lcd/display.xml"
    original = b'<?xml version="1.0"?><root><!--keep--><ManualMode>1</ManualMode><param name="IntervalTime">5</param><untouched>9</untouched></root>'
    phone.files[path] = original
    config = DisplayConfig(phone)
    with pytest.raises(RuntimeError):
        with config.temporary_parameters(path, {"ManualMode": 0, "IntervalTime": 1}):
            assert config.get_parameter(path, "ManualMode") == "0"
            assert config.get_parameter(path, "IntervalTime") == "1"
            assert config.get_parameter(path, "untouched") == "9"
            assert b"<!--keep-->" in phone.files[path]
            raise RuntimeError("case failed")
    assert phone.files == {path: original}


def test_xml_missing_parameter_does_not_mutate_and_failed_write_restores():
    phone = RemotePhone()
    path = "/product_h/config.xml"
    original = b"<root><ManualMode>1</ManualMode></root>"
    phone.files[path] = original
    config = DisplayConfig(phone)
    with pytest.raises(OperationError):
        config.update_parameters(path, {"Missing": 0})
    assert not phone.commands
    phone.fail = lambda command: command.startswith("cat ") and ">" in command
    with pytest.raises(ShellCommandError):
        config.update_parameters(path, {"ManualMode": 0})
    assert phone.files == {path: original}


def test_xml_context_restores_when_upload_cleanup_fails():
    phone = RemotePhone()
    path = "/product_h/config.xml"
    original = b"<root><ManualMode>1</ManualMode></root>"
    phone.files[path] = original
    phone.fail = lambda command: command.startswith("rm -f") and command.endswith(".xml")
    with pytest.raises(ShellCommandError):
        with DisplayConfig(phone).temporary_parameters(path, {"ManualMode": 0}):
            pytest.fail("failed cleanup should prevent entering context")
    assert phone.files[path] == original


def test_lcd_config_lookup_rejects_ambiguous_product_files():
    phone = RemotePhone()
    phone.files = {"/product_h/etc/xml/lcd/LABCConfig_160_a.xml": b"", "/product_h/etc/xml/lcd/LABCConfig_160_b.xml": b""}
    with pytest.raises(OperationError, match="expected one"):
        DisplayConfig(phone).find_lcd_config()


def test_seekbar_requires_unique_target_and_uses_device_coordinates():
    clicks = []
    xml = '<hierarchy><node class="android.widget.SeekBar" resource-id="brightness" bounds="[100,200][900,300]"/><node class="android.widget.SeekBar" resource-id="other" bounds="[100,400][900,500]"/></hierarchy>'
    device = SimpleNamespace(dump_ui_hierarchy=lambda **kwargs: xml, click=lambda **kwargs: clicks.append(kwargs))
    scenarios = DisplayScenarios(device)
    with pytest.raises(OperationError, match="found 2"):
        scenarios.set_brightness_progress(0.5)
    scenarios.set_brightness_progress(0.5, resource_id="brightness")
    assert clicks == [{"point": (500, 250)}]


def test_ui_auto_brightness_is_idempotent_and_verifies_new_state():
    root = ET.fromstring('<hierarchy><node><node text="自动调节"/><node class="android.widget.Switch" checked="true" bounds="[800,100][900,200]"/></node></hierarchy>')
    switch = root.find(".//node[@checked]")
    clicks = []

    def click(**kwargs):
        clicks.append(kwargs)
        switch.set("checked", "false")

    device = SimpleNamespace(dump_ui_hierarchy=lambda **kwargs: ET.tostring(root, encoding="unicode"), click=click)
    scenarios = DisplayScenarios(device)
    scenarios.set_auto_brightness(True)
    assert not clicks
    scenarios.set_auto_brightness(False)
    assert clicks == [{"point": (850, 150)}]


@pytest.fixture
def settings_phone(monkeypatch):
    # 用虚拟时钟覆盖等待超时，不影响其他模块的 time。
    ticks = iter(i / 4 for i in range(200))
    monkeypatch.setattr("exfw.models.display.device.scenarios.time",
                        SimpleNamespace(monotonic=lambda: next(ticks), sleep=lambda _: None))
    phone = SimpleNamespace(actions=[], activity="Settings", get_screen_size=lambda: (1080, 2400))
    phone.top_activity = lambda: ("com.android.settings", phone.activity)
    phone.start_pkg = lambda package: phone.actions.append(package)
    phone.slide = lambda **kwargs: phone.actions.append("swipe")
    phone.dump_ui_hierarchy = lambda **kwargs: '<hierarchy><node text="设置"/></hierarchy>'
    return phone


def test_display_intent_waits_for_page_without_clicking(settings_phone):
    phone = settings_phone
    phone.start_intent = phone.actions.append
    phone.activity = "com.android.settings.Settings$DisplaySettingsActivity"
    pages = iter(['<hierarchy/>', '<hierarchy><node text="亮度"/></hierarchy>'])
    phone.dump_ui_hierarchy = lambda **kwargs: next(pages)
    DisplayScenarios(phone).open_display_settings()
    assert phone.actions == ["android.settings.DISPLAY_SETTINGS"]


@pytest.mark.parametrize("unsupported", [True, False])
def test_display_falls_back_to_stable_list_entry(settings_phone, unsupported):
    phone = settings_phone

    def start(action):
        if unsupported:
            raise ShellCommandError("no activity found")

    def dump(**kwargs):
        if phone.actions == ["com.android.settings", "显示和亮度"]:
            return '<hierarchy><node text="显示和亮度"/><node text="亮度"/></hierarchy>'
        y = next(positions) if phone.actions else 5
        return f'<hierarchy><node text="显示和亮度" bounds="[0,{y}][150,100]"/></hierarchy>'

    def click(*, text):
        assert next(positions, None) is None
        phone.actions.append(text)

    positions = iter([10, 25, 25])
    phone.start_intent = start
    phone.dump_ui_hierarchy = dump
    phone.click = click
    DisplayScenarios(phone).open_display_settings(max_swipes=0)
    assert phone.actions == ["com.android.settings", "显示和亮度"]


def test_display_does_not_retry_lost_connection(settings_phone):
    def disconnected(action):
        raise DeviceUnavailableError("offline")

    settings_phone.start_intent = disconnected
    with pytest.raises(DeviceUnavailableError, match="offline"):
        DisplayScenarios(settings_phone).open_display_settings()
    assert not settings_phone.actions


def test_display_page_search_is_bounded_and_does_not_swipe_after_last_attempt(settings_phone):
    with pytest.raises(OperationError, match="not found"):
        DisplayScenarios(settings_phone).open_display_settings(via_ui=True, max_swipes=2)
    assert settings_phone.actions == ["com.android.settings", "swipe", "swipe"]


def test_intent_quotes_values_and_checks_android_error_output():
    phone = RemotePhone()
    apps = AppsCapability(phone.connection)
    apps.start_intent("android.settings.LOCALE_SETTINGS", extras={"msg": "a'; echo x", "enabled": True})
    assert shlex.split(phone.commands[-1]) == ["am", "start", "-a", "android.settings.LOCALE_SETTINGS", "--es", "msg", "a'; echo x", "--ez", "enabled", "true"]
    phone.shell_checked = lambda cmd, timeout=10: "Error: Activity not found"
    with pytest.raises(OperationError, match="cannot start intent"):
        apps.start_intent("android.settings.LOCALE_SETTINGS")


def test_display_case_teardown_runs_after_failure_without_loading_ai(tmp_path):
    (tmp_path / "test_case.py").write_text('''
import logging, sys
from pathlib import Path
from types import SimpleNamespace
import pytest
from exfw.models.display import DisplayCase
from exfw.models.display.capture import DisplayLogs
from exfw.models.display.preset import DisplayConfig

DisplayConfig.close = lambda self: Path("restored.txt").write_text("restored")
DisplayLogs.stop = lambda self: Path("stopped.txt").write_text("stopped")

@pytest.fixture
def devices():
    def close():
        pytest.fail("display model must not restore device environment implicitly")
    return {"main": SimpleNamespace(serial="SN", environment=SimpleNamespace(close=close))}

class TestDisplay(DisplayCase):
    @pytest.fixture(autouse=True)
    def _inject_common_context(self):
        self.case_artifacts = SimpleNamespace(case_dir=Path("out"))
        self.test_logger = logging.getLogger("display")

    def test_failure(self):
        assert self.device.serial == "SN"
        assert "exfw.aw.ai" not in sys.modules
        assert self.display.device is self.device
        assert self.display_config.device is self.device
        raise RuntimeError("expected case failure")
''', encoding="utf-8")
    result = subprocess.run([sys.executable, "-m", "pytest", "test_case.py", "-q", "-p", "no:cacheprovider"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "expected case failure" in result.stdout, result.stdout + result.stderr
    assert (tmp_path / "restored.txt").read_text() == "restored"
    assert (tmp_path / "stopped.txt").read_text() == "stopped"
