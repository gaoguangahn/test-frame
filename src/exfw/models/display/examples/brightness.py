"""通过 AW 调整系统亮度，确认档位并恢复原设置。"""

from contextlib import ExitStack

import pytest

from exfw.models.display import DisplayCase


class TestBrightness(DisplayCase):
    @pytest.fixture
    def case_setup(self, request):
        display = self.device.display
        with ExitStack() as cleanup:
            cleanup.callback(display.set_auto_brightness, display.get_auto_brightness())
            cleanup.callback(display.set_brightness, display.get_brightness())
            display.set_auto_brightness(False)
            yield request.param

    @pytest.mark.parametrize("case_setup", [{"brightness": 128}], indirect=True)
    def test_brightness(self, case_setup):
        """设置系统亮度并读回档位。"""
        target = case_setup["brightness"]
        self.step("设置系统亮度", target=target)
        self.device.display.set_brightness(target)
        assert self.device.display.get_brightness() == target
