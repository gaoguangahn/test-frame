"""本地 Android MCP 入口，只注册明确提供给 Agent 的工具。"""

from inspect import signature

from mcp.server.fastmcp import FastMCP

from .device_tools import DeviceTools
from .session import DeviceSession


class DeviceMCP(FastMCP):
    def __init__(self, session: DeviceSession):
        super().__init__("exfw-device")
        actions = DeviceTools(session)
        self._parameters = {}
        for tool in (
            session.list_devices, session.connect_device, session.disconnect_device,
            session.find_apps, session.observe, session.find_elements, session.get_screenshot,
            actions.click, actions.long_click, actions.slide, actions.replace_focused_text,
            actions.home, actions.back, actions.open_multitask,
            actions.start_pkg, actions.start_app, actions.stop_app,
        ):
            self.add_tool(tool)
            self._parameters[tool.__name__] = set(signature(tool).parameters)

    async def call_tool(self, name, arguments):
        # FastMCP 默认忽略未知字段，防止拼错的参数使设备按默认值执行。
        if name in self._parameters:
            unknown = arguments.keys() - self._parameters[name]
            if unknown:
                raise ValueError(f"未知参数，未执行：{', '.join(sorted(unknown))}")
        return await super().call_tool(name, arguments)


def main():
    session = DeviceSession()
    server = DeviceMCP(session)
    try:
        server.run(transport="stdio")
    finally:
        session.disconnect_device()
