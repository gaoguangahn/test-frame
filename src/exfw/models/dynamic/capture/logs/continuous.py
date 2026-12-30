"""整轮持续写入本地文件的设备日志。"""
import subprocess
import tempfile
from pathlib import Path

from exfw.aw.device import AdbCommands


_COMMANDS = {
    "jank_log": ("JankRaw.log", ["logcat", "-b", "jank"]),
    "events_log": ("EventsLog.log", ["logcat", "-b", "events"]),
    "adb_log": ("AdbLog.log", ["logcat"]),
    "dmesg_log": ("DmesgLog.log", ["shell", "dmesg", "-w"]),
}
LOGCAT_NAMES = frozenset(name for name, (_, args) in _COMMANDS.items() if args[0] == "logcat")


class ContinuousLog:
    """一个实例对应本轮的一个进程。只有正常停止后才交付文件。"""

    def __init__(self, adb: AdbCommands, name: str, directory: Path):
        self.name = name
        filename, args = _COMMANDS[name]
        self.path = directory / filename
        if name == "dmesg_log":
            adb.shell_checked("dmesg -c")

        # stderr 独立保存，避免设备断连信息被当成业务日志。
        self._errors = tempfile.TemporaryFile()
        try:
            with self.path.open("wb") as output:
                self._proc = adb.start_process(args, stdout=output, stderr=self._errors)
        except BaseException:
            self._errors.close()
            raise

    def stop(self) -> Path:
        with self._errors:
            code = self._proc.poll()
            if code is not None:
                self._errors.seek(0)
                reason = self._errors.read(1024).decode(errors="replace").strip()
                raise RuntimeError(f"日志进程提前退出，退出码 {code} {reason}".rstrip())

            self._proc.terminate()
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=1)
                raise RuntimeError("日志进程未按时停止，已强制结束") from None
        return self.path
