"""管理本进程的设备连接。没有默认主机，带观察编号的调用直接路由到快照所属设备。"""

from itertools import count
from typing import Any

from adbutils import adb
from mcp.server.fastmcp import Image
from pydantic import StrictBool

from exfw.aw.device import AdbDriver
from exfw.aw.device.ui_tree import build_selector
from .session import DeviceSession


class DeviceManager:
    def __init__(self):
        self.sessions: dict[str, DeviceSession] = {}
        # 所有设备共用递增编号，断开重连后也不会复用旧快照编号。
        self._revisions = count(1)

    def list_devices(self) -> list[str]:
        """列出本机在线且已授权的 Android 设备序列号。"""
        return [d.serial for d in adb.device_list()]

    def connect_device(self, serial: str | None = None) -> dict[str, Any]:
        """连接或复用设备并刷新该机观察。多台在线时指定 serial，可同时保持多台连接。"""
        devices = self.list_devices()
        if serial is None and len(devices) == 1:
            serial = devices[0]
        if serial not in devices:
            raise ValueError("请从 list_devices 中指定一台在线设备")
        if serial not in self.sessions:
            self.sessions[serial] = DeviceSession(AdbDriver.connect(serial), self._revisions)
        return self.sessions[serial].observe()

    def by_serial(self, serial: str | None) -> DeviceSession:
        if not self.sessions:
            raise ValueError("请先 connect_device")
        if serial is None:
            if len(self.sessions) != 1:
                raise ValueError("已连接多台设备，请指定 serial")
            return next(iter(self.sessions.values()))
        if serial not in self.sessions:
            raise ValueError("指定设备未连接，请先 connect_device")
        return self.sessions[serial]

    def for_observation(self, observation_id: str) -> DeviceSession:
        for session in self.sessions.values():
            if session.snapshot and session.snapshot.screen.id == observation_id:
                return session
        raise ValueError("请使用目标设备最新 observation_id，必要时调用 observe")

    def disconnect_device(self, serial: str | None = None, all_devices: StrictBool = False) -> str:
        """断开指定设备。单机可省略 serial，全部断开请单独传 all_devices=true。"""
        if all_devices and serial is not None:
            raise ValueError("不能同时指定 serial 和 all_devices=true")
        if not self.sessions and serial is None:
            return "已断开"
        targets = list(self.sessions) if all_devices else [self.by_serial(serial).device.serial]
        errors = []
        for key in targets:
            try:
                self.sessions.pop(key).device.close()
            except Exception as error:
                errors.append(f"{key}: {error}")
        if errors:
            raise RuntimeError("设备关闭异常：" + "，".join(errors))
        return "已断开"

    def observe(self, serial: str | None = None) -> dict[str, Any]:
        """刷新指定设备前台、控件树和截图。仅该机旧编号失效。多机时必须指定 serial。"""
        return self.by_serial(serial).observe()

    def find_apps(self, keyword: str, serial: str | None = None) -> dict[str, Any]:
        """按包名片段查询已安装应用，供 start_pkg 使用。多机时必须指定 serial。"""
        device = self.by_serial(serial).device
        term = keyword.strip().casefold()
        if not term:
            raise ValueError("请提供包名或包名片段")
        packages = sorted(p for p in device.apps.list_packages() if term in p.casefold())
        return {"packages": packages}

    def get_screenshot(self, observation_id: str, full_size: bool = False) -> Image:
        """读同轮缓存画面。默认 JPEG 预览，细节模糊时 full_size=true 返回全尺寸 PNG。点按用千分坐标。"""
        data = self.for_observation(observation_id).snapshot.screenshot(full_size)
        return Image(data=data, format="png" if full_size else "jpeg")

    def find_elements(self, observation_id: str, element_id: str | None = None,
                      parent_id: str | None = None, text: str | None = None,
                      text_contains: str | None = None, description: str | None = None,
                      resourceId: str | None = None, class_name: str | None = None,
                      detail: bool = False, offset: int = 0, limit: int = 40,
                      keyword: str | None = None, textMatches: str | None = None,
                      descriptionMatches: str | None = None, className: str | None = None) -> dict[str, Any]:
        """查本轮全部可见节点。keyword 在文本、描述或资源 ID 中模糊匹配，忽略大小写。
        text_contains 仅匹配文本；textMatches、descriptionMatches 为正则全匹配，其余属性精确匹配，各条件取交集。
        detail=true 另返状态和层级。bounds 为千分坐标。点按使用返回的 element_id。
        未找到时结合 get_screenshot 判断，换页后使用新编号查询。
        """
        if offset < 0 or limit < 1:
            raise ValueError("offset 不能为负，limit 必须为正")
        if className is not None and class_name is not None and className != class_name:
            raise ValueError("className 与 class_name 冲突")
        filters = build_selector(text=text, textMatches=textMatches, description=description,
                                 descriptionMatches=descriptionMatches, resourceId=resourceId,
                                 className=className if className is not None else class_name)
        snapshot = self.for_observation(observation_id).snapshot
        return snapshot.search(filters, element_id=element_id, parent_id=parent_id, contains=text_contains,
                               keyword=keyword, detail=detail, offset=offset, limit=limit)
