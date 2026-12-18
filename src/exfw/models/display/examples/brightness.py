"""示例：使用显示模型调整滑轨，观察新亮度样本，并恢复系统设置。"""

from exfw.models.display import DisplayCase


class TestBrightness(DisplayCase):
    def test_slider_logs(self):
        auto = self.device.get_auto_brightness()
        previous = self.device.get_brightness()
        self.step("进入显示页面")
        self.display.open_display_settings()
        try:
            self.display.set_auto_brightness(False)
            self.step("将滑轨调至一半并等待新亮度样本稳定")
            with self.display_logs.recording():
                mark = self.display_logs.mark()
                self.display.set_brightness_progress(0.5)
                sample = self.display_logs.wait_brightness(since=mark, timeout=15)
                self.test_logger.info("稳定后的亮度日志值 %s", sample.value)
        finally:
            try:
                self.device.set_brightness(previous)
            finally:
                self.device.set_auto_brightness(auto)
