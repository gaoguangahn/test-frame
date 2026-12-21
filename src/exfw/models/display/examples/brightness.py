"""显示用例示例：通过 AW 调整系统亮度并观察新日志，结束后恢复原设置。"""

from contextlib import ExitStack

import pytest

from exfw.models.display import DisplayCase


class TestBrightness(DisplayCase):
    @pytest.fixture
    def case_setup(self, request, _inject_display_context):
        display = self.device.display
        with ExitStack() as cleanup:
            cleanup.callback(display.set_auto_brightness, display.get_auto_brightness())
            cleanup.callback(display.set_brightness, display.get_brightness())
            display.set_auto_brightness(False)
            yield request.param

    @pytest.mark.parametrize("case_setup", [{"brightness": 128}], indirect=True)
    def test_brightness_logs(self, case_setup):
        """调整系统亮度后，确认设置值并等待显示日志出现稳定的新样本。"""
        target = case_setup["brightness"]
        self.step("设置系统亮度", target=target)
        with self.display_logs.recording():
            mark = self.display_logs.mark()
            self.device.display.set_brightness(target)
            assert self.device.display.get_brightness() == target
            sample = self.display_logs.wait_brightness(since=mark, timeout=15)
            self.test_logger.info("稳定后的亮度日志值 %s", sample.value)
