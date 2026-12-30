"""系统状态、时间、设备信息和重启能力。"""

import re
import time

import uiautomator2 as u2

from ...errors import OperationError
from ..adb import wait_for_device_online
from .base import AndroidCapability


class SystemCapability(AndroidCapability):
    def screen_state(self) -> str | None:
        """查询亮灭屏状态。

        返回 AWAKE、SLEEP 或 None；未知状态不可当作已灭屏。
        """
        output = self.shell_cmd("dumpsys power | grep mWakefulness=")

        if "Awake" in output:
            return "AWAKE"
        elif "Asleep" in output or "Dozing" in output:
            return "SLEEP"

        return None

    def lock(self):
        """灭屏。

        先查询屏幕状态，必要时使屏幕休眠。
        """
        screen_state = self.screen_state()
        if screen_state is None:
            raise OperationError("cannot get screen_state")
        if screen_state != "AWAKE":
            self.logger.warning("当前不是已解锁亮屏状态, 锁屏未生效")
            return

        self.device.screen_off()

    def unlock(self):
        """唤醒并尝试解锁。

        仅尝试解除普通锁屏，不能输入密码。
        """
        screen_state = self.screen_state()
        if screen_state is None:
            raise OperationError("cannot get screen_state")
        if screen_state == "AWAKE":
            self.logger.warning("当前已解锁亮屏状态, 解锁未生效")
            return

        self.shell_cmd("input keyevent 224")
        self.shell_cmd("wm dismiss-keyguard")

    def top_activity(self) -> tuple[str | None, str | None]:
        """读取前台页面。

        返回 (包名, 完整 Activity 类名)。解析失败可能为 (None, None)，
        特殊系统窗口可能为 (None, 窗口名)。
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
        """读取单调时间。

        返回设备单调秒数，用于计算经过时长，失败可能返回 0.0。
        可用于与 Trace 对齐。
        """
        result = self.shell_cmd("cat /proc/uptime")
        if not result:  # 拦截空字符串，避免触发异常处理的开销
            return 0.0
        try:
            return float(result.split()[0])
        except Exception as e:
            self.logger.warning(f"获取单调时间戳失败: {e}")
            return 0.0

    def absolute_time(self) -> float:
        """读取绝对时间。

        返回设备 Unix 时间戳，单位秒，失败可能返回 0.0。
        可用于与 Logcat 日期对齐。
        """
        result = self.shell_cmd("date +%s.%N")
        if not result:
            return 0.0
        try:
            return float(result.strip())
        except Exception as e:
            self.logger.warning(f"获取绝对时间戳失败: {e}")
            return 0.0

    def get_detail_info(self) -> dict:
        """查询设备详情。

        返回包含型号、SDK 等信息的字典。
        """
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
        """重启设备。

        重启并重新连接，reboot_wait 单位秒；返回新的 UIAutomator 对象，旧页面对象需重新查询。
        """

        try:
            self.adb_cmd(f"adb -s {self.serial} reboot")

            ok = wait_for_device_online(self.serial, timeout=reboot_wait * 0.8)
            if not ok:
                raise RuntimeError(f"{self.serial} did not come online after reboot")
            time.sleep(2)
            self.connection.reconnect()
            return self.device
        except Exception as e:
            e.add_note(f"设备重启失败：{self.serial}")
            raise

    def reset_uiautomator_service(self):
        """重置自动化服务。

        清理并重启 UIAutomator 服务，仅用于服务异常恢复。
        通过连接后端统一重置服务并验证 UI 请求。
        """
        self.connection.reset_uiautomator_service()
