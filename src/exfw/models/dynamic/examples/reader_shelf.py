"""示例：以可选登录页为例，复用同一组 watcher。桌面类名与控件按现场确认。"""

import time

from exfw.models.dynamic.base_case import DynamicCase


class TestReaderShelf(DynamicCase):
    watcher = [{"text": "一键登录", "action": {"type": "back"}}]

    def test_open_shelf(self):
        self.step("启动阅读应用")
        with self.tracer.collect(self.device.serial, "AppLaunch1", description="启动阅读应用"):
            self.device.start_app(app_name="阅读")
            time.sleep(3)

        self.step("验证书架出现")
        assert self.page_waiter.wait_ui(
            judge_elements={"text": "书架"}, watcher=self.watcher
        ), "启动后未看到书架"

        self.step("返回系统桌面")
        with self.tracer.collect(self.device.serial, "AppExit1", description="阅读应用返回桌面"):
            self.device.home(method="swipe")
            time.sleep(2)
        assert self.page_waiter.wait_activity(
            activity="com.hihonor.android.launcher.unihome.UniHomeLauncher", timeout=3
        ), "用例结束后未回到系统桌面"
