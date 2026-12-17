"""Small, serial-scoped standard-library adb adapter."""

import subprocess
import time
from pathlib import Path

COMMAND_TIMEOUT = 30.0
TRANSFER_TIMEOUT = 60.0
BOOT_TIMEOUT = 300.0
POLL_INTERVAL = 2.0
BOOT_ID_PATH = "/proc/sys/kernel/random/boot_id"


class PreparationError(RuntimeError):
    """Device preparation failed; message includes serial, step and output."""


def _text(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value or ""


class Adb:
    def __init__(self, sn):
        if not isinstance(sn, str) or not sn.strip():
            raise PreparationError(f"SN={sn!r} step=validate serial output=serial must be non-empty")
        self.sn = sn

    def fail(self, step, output):
        raise PreparationError(f"SN={self.sn} step={step} output={output}")

    def run(self, args, step, timeout=COMMAND_TIMEOUT):
        command = ["adb", "-s", self.sn, *args]
        try:
            result = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            self.fail(step, f"timeout={timeout}s; stdout={_text(exc.stdout)!r}; stderr={_text(exc.stderr)!r}")
        except OSError as exc:
            self.fail(step, str(exc))
        if result.returncode:
            self.fail(step, f"exit={result.returncode}; stdout={_text(result.stdout)!r}; stderr={_text(result.stderr)!r}")
        return result

    def shell(self, args, step, timeout=COMMAND_TIMEOUT):
        return _text(self.run(["shell", *args], step, timeout).stdout).strip()

    def remount(self):
        self.run(["remount"], "remount")

    def pull(self, remote, local):
        step = f"pull {remote}"
        self.run(["pull", remote, str(local)], step, TRANSFER_TIMEOUT)
        try:
            content = Path(local).read_bytes()
        except OSError as exc:
            self.fail(step, str(exc))
        return content

    def push(self, local, remote):
        self.run(["push", str(local), remote], f"push {remote}", TRANSFER_TIMEOUT)

    def wait_for_boot(self, previous_boot_id, timeout=None):
        timeout = BOOT_TIMEOUT if timeout is None else timeout
        deadline = time.monotonic() + timeout
        last_output = "no successful boot probe"
        while time.monotonic() < deadline:
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                boot_id = self.shell(["cat", BOOT_ID_PATH], "wait boot_id", min(COMMAND_TIMEOUT, remaining))
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                completed = self.shell(["getprop", "sys.boot_completed"], "wait boot_completed", min(COMMAND_TIMEOUT, remaining))
                last_output = f"previous_boot_id={previous_boot_id!r}; boot_id={boot_id!r}; sys.boot_completed={completed!r}"
                if boot_id and boot_id != previous_boot_id and completed == "1":
                    return boot_id
            except PreparationError as exc:
                last_output = str(exc)
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(POLL_INTERVAL, remaining))
        self.fail("wait for reboot", f"total timeout={timeout}s; {last_output}")
