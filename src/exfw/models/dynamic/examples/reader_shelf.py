"""示例：只测阅读应用启动和退出，遇到登录引导时关闭。桌面类名与控件按现场确认。"""

import time

from exfw.models.dynamic.base_case import DynamicCase


class TestReaderLaunch(DynamicCase):
    watcher = [{"text": "一键登录", "action": {"type": "back"}}]

    def test_launch_reader(self):
        self.step("启动阅读应用")
        with self.tracer.collect(self.device.serial, "AppLaunch1", description="启动阅读应用"):
            self.device.start_app(app_name="阅读")
            time.sleep(3)

        # 登录引导可能不出现，未命中也继续执行。
        self.popup_handler.handle(watcher=self.watcher)

        self.step("返回系统桌面")
        with self.tracer.collect(self.device.serial, "AppExit1", description="阅读应用返回桌面"):
            self.device.home(method="swipe")
            time.sleep(2)
        assert self.page_waiter.wait_activity(
            activity="com.hihonor.android.launcher.unihome.UniHomeLauncher", timeout=3
        ), "用例结束后未回到系统桌面"
