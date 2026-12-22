"""示例：设置页内往返滑动两轮。桌面 Activity 按目标设备确认。"""

import time

from exfw.aw.device import Direction
from exfw.models.dynamic import DynamicCase


class TestSettingsScroll(DynamicCase):
    def test_scroll(self):
        serial = self.device.serial
        self.step("从桌面启动设置")
        with self.tracer.collect(serial, "AppLaunch1", description="启动设置"):
            self.device.start_app(app_name="设置")
            time.sleep(3)

        for index in range(2):
            self.step(f"第 {index + 1} 轮浏览并回到列表顶部")
            with self.tracer.collect(serial, f"AppSwipe{index + 1}", description="列表往返滑动"):
                self.device.swipe(direction=Direction.UP, times=2)
                time.sleep(2)
                self.device.swipe(direction=Direction.DOWN, times=2)
                time.sleep(2)

        self.step("退出设置")
        with self.tracer.collect(serial, "AppExit1", description="返回桌面"):
            self.device.home(method="swipe")
            time.sleep(2)
        assert self.page_waiter.wait_activity(
            activity="com.hihonor.android.launcher.unihome.UniHomeLauncher", timeout=3
        ), "用例结束后未回到系统桌面"
