"""系统状态、时间、设备信息和重启能力。"""

import re
import time

import uiautomator2 as u2

from ...errors import OperationError
from ..backends.adb import wait_for_device_online
from ..backends.uiautomator import wait_for_u2_ready
from .base import AndroidCapability


class SystemCapability(AndroidCapability):
    def screen_state(self) -> str | None:
        output = self.shell_cmd("dumpsys power | grep mWakefulness=")

        if "Awake" in output:
            return "AWAKE"
        elif "Asleep" in output or "Dozing" in output:
            return "SLEEP"

        return None

    def lock(self):
        """锁屏"""
        screen_state = self.screen_state()
        if screen_state is None:
            raise OperationError("cannot get screen_state")
        if screen_state != "AWAKE":
            self.logger.warning("当前不是已解锁亮屏状态, 锁屏未生效")
            return

        self.device.screen_off()

    def unlock(self):
        """解锁, 只能亮屏，需要滑动解锁"""
        screen_state = self.screen_state()
        if screen_state is None:
            raise OperationError("cannot get screen_state")
        if screen_state == "AWAKE":
            self.logger.warning("当前已解锁亮屏状态, 解锁未生效")
            return

        self.shell_cmd("input keyevent 224")
        self.shell_cmd("wm dismiss-keyguard")

    def top_activity(self) -> tuple[str | None, str | None]:
        """获取当前前台包名和 Activity 名称。

        返回:
            (package_name, activity_name)
            解析失败时返回 (None, None)
            特殊系统窗口时返回 (None, window_name)
        """
        output = self.shell_cmd(
            "dumpsys window displays | grep mCurrentFocus", timeout=3
        )
        if not output or not output.strip():
            return None, None

        try:
            focus_line = None
            for line in output.splitlines():
                line = line.strip()
                if "mCurrentFocus" in line and "Window{" in line and "null" not in line:
                    focus_line = line
                    break

            if not focus_line:
                return None, None

            clean_line = " ".join(focus_line.split())
            focus_part = (
                clean_line.split("mCurrentFocus=", 1)[-1].strip().rstrip("}").strip()
            )
            focus_info = focus_part.split()[-1]

            if "/" in focus_info:
                package_name, activity_name = focus_info.split("/", 1)

                if activity_name.startswith("."):
                    activity_name = package_name + activity_name

                return package_name, activity_name

            # 特殊情况：没有斜杠，属于特殊系统窗口（如 HeadsupCardListWindow）
            return None, focus_info
        except Exception as e:
            self.logger.warning(f"解析前台包名失败: {e}")
            return None, None

    def monotonic_time(self) -> float:
        """获取手机当前的单调时间戳 (秒), 可以和trace对齐."""
        result = self.shell_cmd("cat /proc/uptime")
        if not result:  # 拦截空字符串，避免触发异常处理的开销
            return 0.0
        try:
            return float(result.split()[0])
        except Exception as e:
            self.logger.warning(f"获取单调时间戳失败: {e}")
            return 0.0

    def absolute_time(self) -> float:
        """获取手机当前的绝对时间戳 (秒), 用于和 Logcat 日期对齐"""
        result = self.shell_cmd("date +%s.%N")
        if not result:
            return 0.0
        try:
            return float(result.strip())
        except Exception as e:
            self.logger.warning(f"获取绝对时间戳失败: {e}")
            return 0.0

    def get_detail_info(self) -> dict:
        """获取当前设备详细信息"""
        width = 0
        height = 0

        wm_size = self.shell_cmd("wm size")
        match = re.search(r"(\d+)x(\d+)", wm_size)
        if match:
            width = int(match.group(1))
            height = int(match.group(2))

        model = self.shell_cmd("getprop ro.product.model")
        brand = self.shell_cmd("getprop ro.product.brand")
        system_version = self.shell_cmd("getprop ro.build.display.id")
        os_version = self.shell_cmd("getprop ro.build.version.release")
        sdk = self.shell_cmd("getprop ro.build.version.sdk")
        ro_build = self.shell_cmd("getprop ro.build")

        ddr = self.shell_cmd("cat /proc/ddr_info")
        if not ddr:
            ddr = self.shell_cmd("getprop ro.product.ddr_info")

        flash_size = self.shell_cmd("cat /proc/bootdevice/size")
        flash_vid = self.shell_cmd("cat /proc/bootdevice/vid")

        match_size = re.search(r"(?:^|,|\s)(\d+[GT])(?:$|,|\s)", flash_vid)
        storage_size = match_size.group(1) if match_size else ""

        def kb_to_storage(kb: int) -> str:
            gb = kb / 1024 / 1024
            if gb < 8:
                return "8G"
            elif gb < 12:
                return "12G"
            elif gb < 16:
                return "16G"
            elif gb < 24:
                return "24G"
            else:
                return "24G+"

        mem_total = ""
        mem_total_str = self.shell_cmd("cat /proc/meminfo | grep MemTotal")
        match = re.search(r"\d+", mem_total_str)
        if match:
            mem_total = kb_to_storage(int(match.group()))

        return {
            "model": model,
            "brand": brand,
            "system_version": system_version,
            "os_version": os_version,
            "sdk": sdk,
            "resolution": [width, height],
            "ddr": ddr,
            "flash_size": flash_size,
            "flash_vid": flash_vid,
            "ro_build": ro_build,
            "mem_total": mem_total,
            "storage_size": storage_size,
        }

    def reboot_device(self, reboot_wait: int = 300) -> u2.Device:
        """重启设备，会等待设备重启完成，返回新设备对象
        arg:
            - reboot_wait: 重启等待时间，单位秒，默认 300
        return:
            - u2.Device: 新设备对象
        """

        try:
            self.adb_cmd(f"adb -s {self.serial} reboot")

            ok = wait_for_device_online(self.serial, timeout=reboot_wait * 0.8)
            if not ok:
                raise RuntimeError(f"{self.serial} did not come online after reboot")
            time.sleep(2)

            d_new = wait_for_u2_ready(self.serial, timeout=reboot_wait * 0.2)
            self.connection.replace_ui_device(d_new)
            return d_new
        except Exception as e:
            self.logger.error(f"reboot device failed: {e}")
            raise

    def reset_uiautomator_service(self):
        """热重启手机端的 UIAutomator 服务，包含重试和可用性验证机制。"""
        max_retries = 3
        last_error = None

        for i in range(max_retries):
            try:
                self.logger.info(
                    f"尝试重启 UIAutomator 服务 (第 {i + 1}/{max_retries} 次)..."
                )

                # 1. 触发重启
                if hasattr(self.device, "reset_uiautomator"):
                    self.device.reset_uiautomator()
                else:
                    self.device.app_stop("com.github.uiautomator")

                # 2. 缓冲等待：给 Android 系统一点时间注册无障碍服务
                time.sleep(2.0)

                # 3. 连通性验证：发送一个最简单的请求，确认服务真正可用
                _ = self.device.window_size()

                self.logger.info("UIAutomator 服务重启并验证成功！")

                return

            except Exception as e:
                last_error = e
                self.logger.warning(f"第 {i + 1} 次重启/验证失败: {e}")
                time.sleep(2.0)

        self.logger.error(
            "UIAutomator 服务多次重启均失败，可能需要人工介入或硬重启设备。"
        )

        raise RuntimeError("UIAutomator 服务多次重启均失败") from last_error
