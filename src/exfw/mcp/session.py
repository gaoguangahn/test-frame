"""单设备会话。基础手势和模型操作共用连接、快照和动作回执。"""

import re
import time
from typing import Any, Literal

from adbutils import adb
from mcp.server.fastmcp import Image

from exfw.aw.device import AdbDriver, Direction
from .actions import catalog
from .snapshot import Snapshot


class DeviceSession:
    def __init__(self):
        self.device = None
        self.snapshot = None
        self.revision = 0

    def list_devices(self) -> list[str]:
        """列出本机在线且已授权的 Android 设备序列号。"""
        return [d.serial for d in adb.device_list()]

    def connect_device(self, serial: str | None = None) -> dict[str, Any]:
        """连接并返回首轮观察。多台设备必须指定 serial，切换前先断开。"""
        devices = self.list_devices()
        if serial is None and len(devices) == 1:
            serial = devices[0]
        if serial not in devices:
            raise ValueError("请从 list_devices 中指定一台在线设备")
        if self.device and self.device.serial != serial:
            raise ValueError("请先 disconnect_device 再切换设备")
        if not self.device:
            self.device = AdbDriver.connect(serial, prepare=False)
        return self.observe()

    def disconnect_device(self) -> str:
        """释放本进程的设备连接和快照。"""
        device, self.device, self.snapshot = self.device, None, None
        if device:
            device.close()
        return "已断开"

    def observe(self) -> dict[str, Any]:
        """重新采集前台、控件树和截图。返回前 40 个交互控件，旧编号失效。"""
        if not self.device:
            raise ValueError("请先 connect_device")
        self.snapshot = None
        self.revision += 1
        self.snapshot = Snapshot(self.device, self.revision)
        return {"serial": self.device.serial, **self.snapshot.describe()}

    def _current(self, observation_id):
        if not self.snapshot or self.snapshot.screen.id != observation_id:
            raise ValueError("请使用最新 observation_id，必要时调用 observe")
        return self.snapshot

    def get_screenshot(self, observation_id: str, full_size: bool = False) -> Image:
        """读同轮缓存画面。默认 JPEG 预览，细节模糊时 full_size=true 返回全尺寸 PNG。点按用千分坐标。"""
        data = self._current(observation_id).screenshot(full_size)
        return Image(data=data, format="png" if full_size else "jpeg")

    def find_elements(self, observation_id: str, element_id: str | None = None,
                      parent_id: str | None = None, text: str | None = None,
                      text_contains: str | None = None, description: str | None = None,
                      resource_id: str | None = None, class_name: str | None = None,
                      detail: bool = False, offset: int = 0, limit: int = 40,
                      keyword: str | None = None) -> dict[str, Any]:
        """查本轮全部可见节点。keyword 在文本、描述或资源 ID 中模糊匹配，忽略大小写。
        text_contains 仅匹配文本。各条件取交集，detail 增加状态与层级，bounds 为千分坐标。
        未找到时结合 get_screenshot 判断，换页后使用新编号查询。
        """
        if offset < 0 or limit < 1:
            raise ValueError("offset 不能为负，limit 必须为正")
        filters = dict(element_id=element_id, parent_id=parent_id, text=text,
                       description=description, resource_id=resource_id, class_name=class_name)
        return self._current(observation_id).search(filters, text_contains, detail, offset, limit, keyword)

    def _act(self, observation_id, execute, **evidence):
        before = self._current(observation_id).screen
        self.snapshot = None
        try:
            execute(self.device)
        except Exception as error:
            raise RuntimeError(f"动作结果不确定，请先 observe 再判断是否重试。{error}") from error
        time.sleep(1)
        result = dict(before_activity=before.activity, before_package=before.package, **evidence)
        try:
            after = self.observe()
        except Exception as error:
            return {**result, "observation_error": f"动作已发出，请 observe，勿直接重复动作。{error}"}
        return {**result, "after_activity": after["activity"], "after": after}

    def call_action(self, observation_id: str, action: str,
                    args: dict[str, Any] | None = None) -> dict[str, Any]:
        """执行 list_actions 中的单个模型操作，args 填对应关键字参数。操作后使用 after。"""
        entry = catalog().get(action)
        if entry is None:
            raise ValueError("未知或未开放的操作，请先查询 list_actions")
        execute = entry.prepare(args or {})
        return self._act(observation_id, execute, action=action,
                         script_method=entry.script_method, args=args or {})

    def click(self, observation_id: str, element_id: str | None = None,
              point: tuple[int, int] | None = None) -> dict[str, Any]:
        """点本轮元素中心或千分坐标 [x,y]，二选一。返回实际落点与新观察。"""
        pos, evidence = self._current(observation_id).target(element_id, point)
        return self._act(observation_id, lambda d: d.click(point=pos), **evidence)

    def long_click(self, observation_id: str, element_id: str | None = None,
                   point: tuple[int, int] | None = None, duration: float = 1.0) -> dict[str, Any]:
        """长按元素或千分坐标，duration 单位秒。"""
        pos, evidence = self._current(observation_id).target(element_id, point)
        return self._act(observation_id, lambda d: d.long_click(point=pos, duration=duration), **evidence)

    def input_text(self, observation_id: str, text: str) -> dict[str, Any]:
        """替换当前已聚焦输入框的文字。"""
        return self._act(observation_id, lambda d: d.device(focused=True).set_text(text))

    def swipe(self, observation_id: str, direction: Literal["up", "down", "left", "right"],
              times: int = 1, interval: float = 1.0) -> dict[str, Any]:
        """按手指移动方向滑动。次数用 times，间隔为秒，未指定时沿用默认值。"""
        if times < 1 or interval < 0:
            raise ValueError("次数必须为正，间隔不能为负")
        return self._act(observation_id, lambda d: d.slide(
            direction=Direction(direction), times=times, interval=interval))

    def _app(self, observation_id, package_name, method):
        if not re.fullmatch(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+", package_name):
            raise ValueError("请提供有效的 Android 包名")
        return self._act(observation_id, lambda d: method(d, package_name))

    def start_pkg(self, observation_id: str, package_name: str) -> dict[str, Any]:
        """按已确认的包名启动应用。需要桌面入口时请直接找图标点击。"""
        return self._app(observation_id, package_name, AdbDriver.start_pkg)

    def stop_app(self, observation_id: str, package_name: str) -> dict[str, Any]:
        """按包名停止指定应用。"""
        return self._app(observation_id, package_name, AdbDriver.stop_app)

    def home(self, observation_id: str) -> dict[str, Any]:
        """返回系统桌面。"""
        return self._act(observation_id, lambda d: d.home())

    def back(self, observation_id: str) -> dict[str, Any]:
        """返回上一页。"""
        return self._act(observation_id, lambda d: d.back())

    def open_multitask(self, observation_id: str) -> dict[str, Any]:
        """打开多任务界面。"""
        return self._act(observation_id, lambda d: d.open_multitask())
