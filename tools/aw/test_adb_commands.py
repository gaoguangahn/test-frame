"""轻量 ADB 命令入口的离线测试，不连接真机。"""
from unittest.mock import Mock, call, patch

import pytest

from exfw.aw.device import AdbCommands
from exfw.aw.device.android import adb
from exfw.aw.device.errors import DeviceUnavailableError, InvalidArgumentError, ShellCommandError


def test_interleaved_devices_keep_their_own_commands_and_files():
    phones = {"A": Mock(), "B": Mock()}
    a, b = AdbCommands("A"), AdbCommands("B")
    with (
        patch.object(adb.adbutils.adb, "device", side_effect=phones.__getitem__) as connect,
        patch.object(adb.subprocess, "Popen") as popen,
        patch.object(adb.subprocess, "run", return_value=Mock(stdout="ready\n")) as run,
    ):
        a.start_process(["logcat", "-b", "events"], stdout=1, stderr=2)
        b.start_process(["shell", "dmesg", "-w"], stdout=3, stderr=4)
        assert popen.call_args_list == [
            call(["adb", "-s", "A", "logcat", "-b", "events"], stdout=1, stderr=2),
            call(["adb", "-s", "B", "shell", "dmesg", "-w"], stdout=3, stderr=4),
        ]
        assert b.command("adb -s B get-state") == "ready"
        assert run.call_args.args[0] == ["adb", "-s", "B", "get-state"]
        connect.assert_not_called()
        for device in (b, a):
            assert device.stat("/log") is phones[device.serial].sync.stat.return_value
            device.pull("/log", f"{device.serial}/log")
        for serial, phone in phones.items():
            phone.sync.pull.assert_called_once_with("/log", f"{serial}/log", exist_ok=True)
        assert connect.call_args_list == [call("B"), call("A")]


def test_cannot_change_target_or_reuse_closed_client():
    a = AdbCommands("A")
    with pytest.raises(AttributeError):
        setattr(a, "serial", "B")
    with patch.object(adb.subprocess, "Popen") as popen:
        with pytest.raises(InvalidArgumentError):
            a.command("adb -s B get-state")
        with pytest.raises(InvalidArgumentError):
            a.start_process(["-s", "B", "logcat"], stdout=1, stderr=2)
        a.close()
        with pytest.raises(DeviceUnavailableError):
            a.start_process(["logcat"], stdout=1, stderr=2)
        popen.assert_not_called()


def test_shell_result_keeps_partial_output_and_checked_raises():
    a = AdbCommands("A")
    phone = Mock()
    phone.shell.return_value = "ready\n"
    phone.shell2.return_value = Mock(returncode=1, stdout="good", stderr="denied", output="good\ndenied")
    with patch.object(adb.adbutils.adb, "device", return_value=phone):
        assert a.shell("adb shell getprop") == "ready"
        phone.shell.assert_called_once_with("getprop", timeout=10)
        result = a.shell_result("cat good bad", timeout=5)
        assert (result.returncode, result.stdout, result.stderr) == (1, "good", "denied")
        phone.shell2.assert_called_once_with("cat good bad", timeout=5, v2=True)
        with pytest.raises(ShellCommandError, match="denied"):
            a.shell_checked("cat good bad")
        phone.shell2.side_effect = TimeoutError("offline")
        with pytest.raises(ShellCommandError, match="TimeoutError"):
            a.shell_result("cat good bad")
