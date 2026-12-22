"""示例：在允许写入日志标记的测试设备上，仅检查本次启动后产生的应用日志。"""

import time
from uuid import uuid4

from exfw.aw.logcat import CmdRunner
from exfw.models.generic import GenericCase


class TestLaunchLog(GenericCase):
    def test_startup_ready(self):
        path = self.case_artifacts.case_dir / "startup.log"
        cmd = ["adb", "-s", self.device.serial, "logcat", "-v", "threadtime"]
        capture = CmdRunner(str(path), cmd, "startup", self.test_logger)
        marker = uuid4().hex
        keyword = "DemoStartupReady"
        self.step("开始采集并标记本次启动")
        capture.start()
        try:
            # logcat 可能先回放历史，等标记到达再触发目标操作。
            self.device.shell_cmd(f"log -t EXFW {marker}")
            with path.open("rb") as stream:
                self._wait_line(capture, stream, marker)
                self.step("启动示例应用并等待就绪日志")
                self.device.start_pkg("com.example.demo")
                self._wait_line(capture, stream, keyword)
        finally:
            capture.stop()

    @staticmethod
    def _wait_line(capture, stream, expected, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not capture.is_running():
                raise RuntimeError(f"logcat 已退出，请检查 {stream.name}")
            offset = stream.tell()
            line = stream.readline()
            if not line.endswith(b"\n"):
                stream.seek(offset)
                time.sleep(0.1)
            elif expected.encode("utf-8") in line:
                return
        raise AssertionError(f"{timeout} 秒内未发现 {expected}，详见 {stream.name}")
