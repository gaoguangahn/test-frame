import time

import uiautomator2 as u2

from .base.mixin_base import AdbMixinBase
from .constants import DESKTOP_PACKAGE
from .exception import InvalidArgumentError, OperationError
from .model.direction import Direction


class AdbInteractionMixin(AdbMixinBase):
    """提供控件定位、点击、滑动、拖动和文本输入。"""

    def press(self, key: str | int, meta: int | None = None):
        """按下设备按键，支持按键名称或 Android 键码。数字键码可带修饰键掩码。"""
        return self.device.press(key, meta=meta)

    def _build_selector(
        self,
        *,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
    ):
        selector = {}
        if text is not None:
            selector["text"] = text
        if textMatches is not None:
            selector["textMatches"] = textMatches
        if resourceId is not None:
            selector["resourceId"] = resourceId
        if description is not None:
            selector["description"] = description
        if descriptionMatches is not None:
            selector["descriptionMatches"] = descriptionMatches
        if className is not None:
            selector["className"] = className
        return selector

    def find_element(
        self,
        *,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
        timeout=1,
    ) -> u2.UiObject | None:
        selector = self._build_selector(
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
        )

        if selector:
            obj = self.device(**selector)
            if obj.wait(timeout=timeout):
                return obj
            return None

        return None

    def click(
        self,
        *,
        obj: u2.UiObject | None = None,
        point=None,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
    ):
        """点击一个元素, 支持已查找到的 UiObject、selector 或坐标。"""

        if obj is not None:
            obj.click()
            return

        obj = self.find_element(
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
            timeout=1,
        )

        if obj is not None:
            obj.click()
            return

        if point is not None:
            x, y = point
            self.device.click(x, y)
            return

        raise OperationError("click failed")

    def double_click(
        self,
        *,
        obj: u2.UiObject | None = None,
        point=None,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
        duration=0.1,
    ):
        """双击某个元素, 支持已查找到的 UiObject、selector 或坐标。"""

        if obj is not None:
            x, y = obj.center()
            self.device.double_click(x, y, duration=duration)
            return

        obj = self.find_element(
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
            timeout=1,
        )
        if obj is not None:
            x, y = obj.center()
            self.device.double_click(x, y, duration=duration)
            return

        if point is not None:
            x, y = point
            self.device.double_click(x, y, duration=duration)
            return

        raise OperationError("double click failed")

    def long_click(
        self,
        *,
        obj: u2.UiObject | None = None,
        point=None,
        text=None,
        textMatches=None,
        resourceId=None,
        description=None,
        descriptionMatches=None,
        className=None,
        duration=1.0,
    ):
        """长按某个元素, 支持已查找到的 UiObject、selector 或坐标。"""

        if obj is not None:
            x, y = obj.center()
            self.device.long_click(x, y, duration=duration)
            return

        obj = self.find_element(
            text=text,
            textMatches=textMatches,
            resourceId=resourceId,
            description=description,
            descriptionMatches=descriptionMatches,
            className=className,
            timeout=1,
        )
        if obj is not None:
            x, y = obj.center()
            self.device.long_click(x, y, duration=duration)
            return

        if point is not None:
            x, y = point
            self.device.long_click(x, y, duration=duration)
            return

        raise OperationError("long click failed")

    def _swipe(self, *, start, end, steps: int = 10):
        """按起止坐标执行一次底层滑动。"""
        self.device.swipe(start[0], start[1], end[0], end[1], steps=steps)

    def drag(self, start, end, duration: float):
        """拖动"""
        if not (
            isinstance(start, (list, tuple))
            and isinstance(end, (list, tuple))
            and len(start) == 2
            and len(end) == 2
        ):
            raise InvalidArgumentError(f"invalid drag coordinates: {start}->{end}")

        self.device.drag(start[0], start[1], end[0], end[1], duration)

    def set_text(self, text: str, obj: u2.UiObject | None = None):
        """输入文本, obj 为 None 时, 在聚焦控件输入或者adb输入"""
        if not isinstance(text, str):
            raise InvalidArgumentError(f"invalid text: {text}")

        if obj is not None:
            obj.set_text(text, timeout=3)
            return

        if any("\u4e00" <= ch <= "\u9fff" for ch in text):
            self.device(focused=True).set_text(text, timeout=3)
        else:
            safe = text.replace(" ", "%s")
            self.device.shell(f"input text {safe}", timeout=3)


class AdbActionMixin(AdbInteractionMixin):
    """提供应用启停、系统导航和面板等设备动作及相关状态查询。"""

    def screen_state(self) -> str | None:
        output = self.shell_cmd("dumpsys power | grep mWakefulness=")

        if "Awake" in output:
            return "AWAKE"
        elif "Asleep" in output or "Dozing" in output:
            return "SLEEP"

        return None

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

    def start_pkg(self, package_name: str):
        """通过包名启动应用"""
        if not package_name:
            raise InvalidArgumentError("package_name is empty")

        self.device.app_start(package_name)

    def start_app(self, app_name: str, max_pages: int = 6):
        """通过APP名称启动应用"""

        # 连续点击两次 home 键，确保进入桌面第一页
        self.press("home")
        time.sleep(0.5)
        self.press("home")
        time.sleep(0.5)

        selectors = [
            {"text": app_name},
            {"description": app_name},
        ]

        for _ in range(max_pages):
            for kwargs in selectors:
                obj = self.device(**kwargs)
                if obj.exists(timeout=1):
                    obj.click()
                    return

            self.home_slide(direction=Direction.LEFT, steps=8)
            time.sleep(0.5)

        raise OperationError(f"{app_name} not found")

    def stop_app(self, package_name: str | None = None, desktop: str | None = None):
        """停止APP, 未指明包名则停止当前应用"""
        if package_name is not None and not isinstance(package_name, str):
            raise InvalidArgumentError("package_name must be string")

        if package_name:
            self.device.app_stop(package_name)
            return

        pkg, _ = self.top_activity()
        if not pkg:
            raise OperationError("cannot get current package")

        desktop_pkg = [desktop] if desktop else DESKTOP_PACKAGE

        if pkg in desktop_pkg:
            raise OperationError("current app is desktop")

        self.device.app_stop(pkg)

    def swipe(
        self,
        *,
        start=None,
        end=None,
        direction=None,
        steps: int = 10,
        times: int = 1,
        interval: float = 1.0,
    ):
        """在当前应用内滑动，支持起止坐标或方向。"""
        self._slide(
            start=start,
            end=end,
            direction=direction,
            steps=steps,
            times=times,
            interval=interval,
        )

    def home_slide(
        self,
        *,
        start=None,
        end=None,
        direction=None,
        steps: int = 10,
        times: int = 1,
        interval: float = 1.0,
    ):
        """在桌面滑动，支持起止坐标或方向。"""
        self._slide(
            start=start,
            end=end,
            direction=direction,
            steps=steps,
            times=times,
            interval=interval,
        )

    def hiboard_slide(self, *, direction: Direction, steps: int = 10):
        """滑入或滑出负一屏。"""
        self._slide(direction=direction, steps=steps)

    def home_search_slide(self, *, steps: int = 10):
        """在桌面下拉打开搜索。"""
        self._slide(direction=Direction.DOWN, steps=steps)

    def _slide(
        self,
        *,
        start=None,
        end=None,
        direction=None,
        steps: int = 10,
        times: int = 1,
        interval: float = 1.0,
    ):
        """解析滑动参数并按指定次数执行手势。"""

        if times <= 0:
            raise InvalidArgumentError("swipe times must be greater than 0")

        if direction is not None:
            x_mid = int(self.width / 2)
            y_mid = int(self.height / 2)

            if direction == Direction.LEFT:
                start = (int(self.width * 0.85), y_mid)
                end = (int(self.width * 0.15), y_mid)
            elif direction == Direction.RIGHT:
                start = (int(self.width * 0.15), y_mid)
                end = (int(self.width * 0.85), y_mid)
            elif direction == Direction.UP:
                start = (x_mid, int(self.height * 0.65))
                end = (x_mid, int(self.height * 0.3))
            elif direction == Direction.DOWN:
                start = (x_mid, int(self.height * 0.4))
                end = (x_mid, int(self.height * 0.8))
            elif direction == Direction.DOWN_SLIGHT:
                start = (x_mid, int(self.height * 0.4))
                end = (x_mid, int(self.height * 0.5))
            else:
                raise InvalidArgumentError(f"invalid swipe direction: {direction}")

        if not (
            isinstance(start, (list, tuple))
            and isinstance(end, (list, tuple))
            and len(start) == 2
            and len(end) == 2
        ):
            raise InvalidArgumentError(f"invalid swipe coordinates: {start} -> {end}")

        if not all(isinstance(v, (int, float)) for v in (*start, *end)):
            raise InvalidArgumentError(f"invalid swipe coordinates: {start} -> {end}")

        for i in range(times):
            self._swipe(start=start, end=end, steps=steps)
            if i < times - 1:
                time.sleep(interval)

    def back(self, method: str = "key"):
        """返回，支持 "key" 和 "swipe" 两种方式"""
        if method == "key":
            self.press("back")
        elif method == "swipe":
            mid_y = int(self.height * 0.5)
            mid_x = int(self.width * 0.5)
            self._swipe(start=(0, mid_y), end=(mid_x, mid_y), steps=8)
        else:
            err_msg = f"invalid back method: {method}"
            raise InvalidArgumentError(err_msg)

    def open_multitask(self, method: str = "key"):
        """打开多任务

        Args:
            method (str): 打开多任务的方式, 支持 "key" 和 "swipe"
        """
        if method == "key":
            self.press("recent")
        elif method == "swipe":
            mid_x = int(self.width * 0.5)
            start_y = int(self.height - 1)
            end_y = int(self.height * 0.5)

            self.device.touch.down(mid_x, start_y)
            self.device.touch.move(mid_x, end_y)
            time.sleep(0.3)
            self.device.touch.up(mid_x, end_y)
        else:
            err_msg = f"invalid open_multitask method: {method}"
            raise InvalidArgumentError(err_msg)

    def home(self, method: str = "key"):
        """返回桌面, 支持 "key" 和 "swipe" 两种方式"""
        if method == "key":
            self.press("home")

        elif method == "swipe":
            mid_x = int(self.width * 0.5)
            self._swipe(
                start=(mid_x, self.height - 1),
                end=(mid_x, int(self.height * 0.6)),
                steps=15,
            )

        else:
            err_msg = f"invalid home method: {method}"
            raise InvalidArgumentError(err_msg)

    def open_control(self):
        """下拉打开右上控制中心"""
        x = int(self.width * 0.8)
        end_y = int(self.height * 0.15)
        self._swipe(start=(x, 0), end=(x, end_y))

    def open_notification(self, method: str = "key"):
        """打开通知栏, 支持 "key" 和 "swipe" 两种方式"""
        if method == "key":
            self.device.open_notification()
        elif method == "swipe":
            x = int(self.width * 0.2)
            end_y = int(self.height * 0.15)
            self._swipe(start=(x, 0), end=(x, end_y))
        else:
            raise InvalidArgumentError(f"invalid open_notification method: {method}")
