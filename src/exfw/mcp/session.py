"""单设备会话。设备动作共用连接、快照和回执。"""

import time
from typing import Any

from adbutils import adb
from mcp.server.fastmcp import Image

from exfw.aw.device import AdbDriver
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
        """连接并返回首轮观察。多台设备必须指定 serial，切换前先断开。动作使用返回的 observation_id。"""
        devices = self.list_devices()
        if serial is None and len(devices) == 1:
            serial = devices[0]
        if serial not in devices:
            raise ValueError("请从 list_devices 中指定一台在线设备")
        if self.device and self.device.serial != serial:
            raise ValueError("请先 disconnect_device 再切换设备")
        if not self.device:
            self.device = AdbDriver.connect(serial)
        return self.observe()

    def find_apps(self, keyword: str) -> dict[str, Any]:
        """按包名片段查询已安装应用，供 start_pkg 使用。桌面图标名用桌面快照的 find_elements 获取。"""
        if not self.device:
            raise ValueError("请先 connect_device")
        term = keyword.strip().casefold()
        if not term:
            raise ValueError("请提供包名或包名片段")
        packages = sorted(p for p in self.device.apps.list_packages() if term in p.casefold())
        return {"packages": packages}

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
        text_contains 仅匹配文本。各条件取交集，detail=true 增加状态、层级和本轮唯一的 locator_candidates，可直接将一组属性传给 click，bounds 为千分坐标。
        未找到时结合 get_screenshot 判断，换页后使用新编号查询。
        """
        if offset < 0 or limit < 1:
            raise ValueError("offset 不能为负，limit 必须为正")
        filters = dict(element_id=element_id, parent_id=parent_id, text=text,
                       description=description, resource_id=resource_id, class_name=class_name)
        snapshot = self._current(observation_id)
        result = snapshot.search(filters, text_contains, detail, offset, limit, keyword)
        if detail:
            for item in result["elements"]:
                item["locator_candidates"] = snapshot.locators(item)
        return result

    def _execute(self, snapshot, action, args, evidence=None, *, redact=False):
        # 动作名来自独立工具中的固定值，和工具调用参数无关。
        execute = getattr(self.device, action)
        # 参数无效时保留快照，动作一旦发出就不得再次使用旧编号。
        before = snapshot.screen if snapshot else None
        self.snapshot = None
        try:
            execute(**args)
        except Exception as error:
            raise RuntimeError(f"动作结果不确定，请先 observe 再判断是否重试。{error}") from error

        time.sleep(1)
        result = dict(action=action, args={} if redact else args,
                      before_activity=before.activity if before else None,
                      before_package=before.package if before else None)
        if evidence:
            result.update(evidence)
        try:
            after = self.observe()
        except Exception as error:
            return {**result, "observation_error": f"动作已发出，请 observe，勿直接重复动作。{error}"}
        return {**result, "after_activity": after["activity"], "after": after}
