"""动态预置公开入口与独立 CLI；所有设备交互都在 ADB 边界模拟。"""
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


RC_PATH = "/system/etc/init/perfetto.rc"
PROP_PATH = "/system/build.prop"
BOOT_ID_PATH = "/proc/sys/kernel/random/boot_id"
XML_PATH = "/data/system/hiview/logsizecheck_config.xml"
XML_CONTENT = b'<config>\n  <switch name="logsizecheck" value="off"/>\n</config>\n'
EXPECTED_PROPERTIES = {
    "persist.sys.pg_usb_debug": "true",
    "ro.config.anim_jank_threshold": "33",
    "ro.logsystem.usertype": "1",
}
# Include unrelated nobody tokens in comments, supplementary groups, other
# services and on-actions so a global replacement cannot pass this fixture.
RC_ORIGINAL = """# nobody must stay in this comment
service traced /system/bin/traced
    class late_start
    user nobody # traced identity
    group nobody shell nobody
    socket traced_consumer stream 0666 nobody nobody

service unrelated /system/bin/other
    user nobody
    group nobody shell
    onrestart exec_background - nobody shell -- /system/bin/other

service traced_probes /system/bin/traced_probes
\tuser nobody
\tgroup nobody readproc nobody
\tonrestart exec_background - nobody shell -- /system/bin/traced_probes --cleanup-after-crash
    disabled

on property:persist.traced.enable=1
    start traced
    exec_background - nobody shell -- /system/bin/other
""".replace("\n", "\r\n").encode()
RC_EXPECTED = RC_ORIGINAL
for before, after in [
    (b"user nobody # traced identity", b"user root # traced identity"),
    (b"group nobody shell nobody", b"group root shell nobody"),
    (b"\tuser nobody", b"\tuser root"),
    (b"\tgroup nobody readproc nobody", b"\tgroup root readproc nobody"),
    (b"- nobody shell -- /system/bin/traced_probes --cleanup-after-crash",
     b"- root shell -- /system/bin/traced_probes --cleanup-after-crash"),
]:
    RC_EXPECTED = RC_EXPECTED.replace(before, after)


class FakeAdb:
    """Byte-oriented device filesystem and boot state behind subprocess.run."""

    def __init__(self, properties=b"ro.unrelated=keep\r\n"):
        self.files = {RC_PATH: RC_ORIGINAL, PROP_PATH: properties, XML_PATH: XML_CONTENT}
        self.calls = []
        self.timeouts = []
        self.props = {}
        self.reboots = 0
        self.boot_probe = 0
        self.boot_complete = False
        self.fail_command = None
        self.xml_failure = False
        self.property_override = {}
        self.remount_output = b"remount succeeded\n"

    def run(self, command, **kwargs):
        assert command[:3] == ["adb", "-s", "SN"]
        assert kwargs["capture_output"] is True
        assert kwargs["timeout"] > 0
        assert not kwargs.get("shell", False)
        args = command[3:]
        self.calls.append(args)
        self.timeouts.append(kwargs["timeout"])
        if self.xml_failure and args[:2] in (["exec-out", "cat"], ["shell", "cat"]) and args[2] == XML_PATH:
            return subprocess.CompletedProcess(command, 1, b"", b"XML unavailable")
        if args == self.fail_command:
            return subprocess.CompletedProcess(command, 1, b"", b"fake permission denied")
        output = b""
        if args == ["remount"]:
            output = self.remount_output
        elif args == ["shell", "pm", "bg-dexopt-job"]:
            output = b"Success\n"
        elif args[0] == "pull":
            Path(args[2]).write_bytes(self.files[args[1]])
        elif args[0] == "push":
            self.files[args[2]] = Path(args[1]).read_bytes()
        elif args[:2] in (["exec-out", "cat"], ["shell", "cat"]):
            path = args[2]
            if path == BOOT_ID_PATH:
                if self.reboots:
                    self.boot_probe += 1
                # First probe is a still-live old boot reporting completed=1.
                generation = self.reboots - (self.boot_probe <= 1) if self.reboots else 0
                output = f"boot-{generation}\n".encode()
            else:
                output = self.files[path]
        elif args[:2] == ["shell", "setprop"]:
            self.props[args[2]] = args[3]
        elif args == ["reboot"]:
            self.reboots += 1
            self.boot_probe = 0
            self.boot_complete = False
            for line in self.files[PROP_PATH].decode().splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    key, value = line.split("=", 1)
                    self.props[key.strip()] = value.strip()
        elif args[:2] == ["shell", "getprop"]:
            key = args[2]
            if key == "sys.boot_completed":
                value = "0" if self.boot_probe == 2 else "1"
                self.boot_complete = self.boot_probe >= 3
            else:
                assert self.boot_complete, "verified properties before a new completed boot"
                value = self.property_override.get(key, self.props.get(key, ""))
            output = (value + "\n").encode()
        else:
            raise AssertionError(f"Unexpected ADB command: {args}")
        return subprocess.CompletedProcess(command, 0, output, b"")


@pytest.fixture
def fake_adb(monkeypatch):
    device = FakeAdb()
    monkeypatch.setattr(subprocess, "run", device.run)
    monkeypatch.setattr("exfw.models.dynamic.preset.adb.time.sleep", lambda _: None)
    return device


def test_prepare_does_not_interpret_remount_output_keywords(fake_adb):
    from exfw.models.dynamic.preset import prepare_device

    fake_adb.remount_output = (
        b"No overlayfs candidate was found for /patch_hn\n"
        b"Overlayfs setup for /patch_hn failed, skipping\n"
        b"Remounted /system as RW\n"
    )
    prepare_device("SN")
    assert fake_adb.files[RC_PATH] == RC_EXPECTED
    assert fake_adb.reboots == 1


def test_prepare_transforms_only_five_rc_identities_and_reboots_once_per_call(fake_adb):
    from exfw.models.dynamic.preset import prepare_device

    prepare_device("SN")
    assert fake_adb.files[RC_PATH] == RC_EXPECTED
    assert fake_adb.reboots == 1
    assert fake_adb.calls.index(["shell", "cat", BOOT_ID_PATH]) < fake_adb.calls.index(["reboot"])
    first_files = dict(fake_adb.files)
    first_call_count = len(fake_adb.calls)
    prepare_device("SN")
    assert fake_adb.files == first_files
    assert fake_adb.reboots == 2
    assert fake_adb.calls[first_call_count:].count(["reboot"]) == 1
    for path in (RC_PATH, PROP_PATH):
        assert any(args[:2] == ["pull", path] for args in fake_adb.calls)
        assert any(args[0] == "push" and args[2] == path for args in fake_adb.calls)
        assert ["exec-out", "cat", path] not in fake_adb.calls
        assert ["shell", "cat", path] not in fake_adb.calls
    assert ["shell", "setprop", "persist.sys.pg_usb_debug", "true"] in fake_adb.calls
    for key in EXPECTED_PROPERTIES:
        assert ["shell", "getprop", key] in fake_adb.calls


@pytest.mark.parametrize("original, expected", [
    (b"# keep\r\nro.config.anim_jank_threshold=99\r\nro.logsystem.usertype=3\r\nother=nobody\r\n",
     b"# keep\r\nro.config.anim_jank_threshold=33\r\nro.logsystem.usertype=1\r\nother=nobody\r\n"),
    (b"other=keep", b"other=keep\nro.config.anim_jank_threshold=33\nro.logsystem.usertype=1\n"),
    (b"# ro.config.anim_jank_threshold=77\nro.config.anim_jank_threshold=99\n"
     b" ro.config.anim_jank_threshold = 55 \nro.logsystem.usertype=3\nro.logsystem.usertype=4\n",
     b"# ro.config.anim_jank_threshold=77\nro.config.anim_jank_threshold=33\n"
     b" ro.config.anim_jank_threshold = 33 \nro.logsystem.usertype=1\nro.logsystem.usertype=1\n"),
], ids=["update-existing", "append-missing", "update-all-duplicates"])
def test_prepare_updates_build_properties_without_changing_unrelated_bytes(fake_adb, original, expected):
    from exfw.models.dynamic.preset import prepare_device

    fake_adb.files[PROP_PATH] = original
    prepare_device("SN")
    assert fake_adb.files[PROP_PATH] == expected
    assert fake_adb.reboots == 1


@pytest.mark.parametrize("command", [["remount"], ["shell", "setprop", "persist.sys.pg_usb_debug", "true"]],
                         ids=["remount-failure", "setprop-failure"])
def test_prepare_command_failure_is_reported_and_does_not_reboot(fake_adb, command):
    from exfw.models.dynamic.preset import PreparationError, prepare_device

    fake_adb.fail_command = command
    with pytest.raises(PreparationError) as error:
        prepare_device("SN")
    assert "SN" in str(error.value)
    assert "fake permission denied" in str(error.value)
    assert fake_adb.reboots == 0


@pytest.mark.parametrize("key", list(EXPECTED_PROPERTIES))
def test_prepare_rejects_mismatched_properties_after_reboot(fake_adb, key):
    from exfw.models.dynamic.preset import PreparationError, prepare_device

    fake_adb.property_override[key] = "wrong-value"
    with pytest.raises(PreparationError) as error:
        prepare_device("SN")
    assert key in str(error.value)
    assert "SN" in str(error.value)
    assert "wrong-value" in str(error.value)
    assert fake_adb.reboots == 1


@pytest.mark.parametrize("unavailable", [False, True], ids=["switch-logged", "read-failure-nonfatal"])
def test_prepare_only_reads_xml_and_does_not_block_on_xml_read_failure(fake_adb, caplog, unavailable):
    from exfw.models.dynamic.preset import prepare_device

    fake_adb.xml_failure = unavailable
    with caplog.at_level("INFO"):
        prepare_device("SN")
    reads = [args for args in fake_adb.calls
             if args[:2] in (["shell", "cat"], ["exec-out", "cat"]) and args[2] == XML_PATH]
    assert reads, "device XML must be read for the manual switch diagnostic"
    assert fake_adb.files[XML_PATH] == XML_CONTENT
    assert not any(args[0] in ("push", "pull") and XML_PATH in args for args in fake_adb.calls)
    assert fake_adb.reboots == 1
    if not unavailable:
        assert '<switch name="logsizecheck" value="off"/>' in caplog.text
    else:
        assert "XML" in caplog.text or "xml" in caplog.text


def test_preset_import_does_not_load_device_drivers_or_pytest(tmp_path):
    source = Path(__file__).resolve().parents[1] / "src"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(source)
    result = subprocess.run(
        [sys.executable, "-c", """
import importlib
import sys
module = importlib.import_module('exfw.models.dynamic.preset')
assert callable(module.prepare_device)
for name in sys.modules:
    assert not (name == 'pytest' or name.startswith('pytest.')
                or name == '_pytest' or name.startswith('_pytest.')
                or name == 'uiautomator2' or name.startswith('uiautomator2.')
                or 'driver' in name.split('.')), name
"""],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_prepare_compiles_after_property_changes_before_reboot(fake_adb):
    from exfw.models.dynamic.preset import prepare_device

    prepare_device("SN", compilation_timeout=37)
    compile_command = ["shell", "pm", "bg-dexopt-job"]
    compile_index = fake_adb.calls.index(compile_command)
    assert fake_adb.calls.count(compile_command) == 1
    assert fake_adb.timeouts[compile_index] == 37
    property_push = next(index for index, args in enumerate(fake_adb.calls)
                         if args[0] == "push" and args[2] == PROP_PATH)
    set_property = fake_adb.calls.index(["shell", "setprop", "persist.sys.pg_usb_debug", "true"])
    assert max(property_push, set_property) < compile_index
    assert compile_index < fake_adb.calls.index(["reboot"])


def test_prepare_compilation_failure_does_not_reboot(fake_adb):
    from exfw.models.dynamic.preset import PreparationError, prepare_device

    fake_adb.fail_command = ["shell", "pm", "bg-dexopt-job"]
    with pytest.raises(PreparationError) as error:
        prepare_device("SN")
    assert "SN" in str(error.value)
    assert "fake permission denied" in str(error.value)
    assert fake_adb.reboots == 0
    assert ["shell", "getprop", "ro.logsystem.usertype"] not in fake_adb.calls


def test_optimize_compilation_is_serial_scoped_with_default_timeout(fake_adb):
    from exfw.models.dynamic.preset.compilation import optimize_compilation

    optimize_compilation("SN")
    assert fake_adb.calls == [["shell", "pm", "bg-dexopt-job"]]
    assert fake_adb.timeouts == [1800]
    assert fake_adb.reboots == 0


@pytest.mark.parametrize("failure, exit_code", [
    (None, 0), ("second device preset failed", 1), (KeyboardInterrupt(), 130),
], ids=["all-prepared", "second-fails", "interrupted"])
def test_cli_prepares_only_unique_main_serials_and_stops_on_failure(tmp_path, monkeypatch, failure, exit_code):
    cli = importlib.import_module("exfw.models.dynamic.preset.__main__")
    from exfw.models.dynamic.preset import PreparationError

    project = tmp_path / "project.yaml"
    project.write_text(json.dumps({"testbeds": {
        "first": {"devices": [{"name": "helper", "serial": "HELPER", "driver": "adb"},
                                {"name": "main", "serial": "A", "driver": "adb"}]},
        "duplicate": {"devices": [{"name": "main", "serial": "A", "driver": "adb"}]},
        "second": {"devices": [{"name": "main", "serial": "B", "driver": "adb"}]},
        "third": {"devices": [{"name": "main", "serial": "C", "driver": "adb"}]},
    }}), encoding="utf-8")
    events = []

    def prepare(serial, logger=None, *, compilation_timeout=1800):
        assert logger is not None
        events.append((serial, compilation_timeout))
        if serial == "B" and failure is not None:
            if isinstance(failure, str):
                raise PreparationError(failure)
            raise failure

    monkeypatch.setattr(cli, "prepare_device", prepare)
    assert cli.main(["--project-config", str(project), "--compilation-timeout", "37"]) == exit_code
    assert events == [("A", 37), ("B", 37)] + ([] if failure else [("C", 37)])


def test_cli_validates_all_testbeds_before_preparing_any_device(tmp_path, monkeypatch):
    cli = importlib.import_module("exfw.models.dynamic.preset.__main__")
    project = tmp_path / "project.yaml"
    project.write_text(json.dumps({"testbeds": {
        "valid": {"devices": [{"name": "main", "serial": "A"}]},
        "invalid": {"devices": [{"name": "helper", "serial": "HELPER"}]},
    }}), encoding="utf-8")
    calls = []
    monkeypatch.setattr(cli, "prepare_device", lambda *args, **kwargs: calls.append(args))
    assert cli.main(["--project-config", str(project)]) == 2
    assert calls == []


@pytest.mark.parametrize("arguments, exit_code", [
    (["--help"], 0), (["--project-config", "missing-project.yaml"], 2),
], ids=["help", "configuration-error"])
def test_cli_subprocess_without_adb(tmp_path, arguments, exit_code):
    source = Path(__file__).resolve().parents[1] / "src"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(source)
    # An empty executable search path makes accidental real-device use impossible.
    env["PATH"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-m", "exfw.models.dynamic.preset", *arguments],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == exit_code, result.stdout + result.stderr
    if exit_code == 0:
        assert "--project-config" in result.stdout
        assert "--compilation-timeout" in result.stdout
    else:
        assert "missing-project.yaml" in result.stdout + result.stderr
