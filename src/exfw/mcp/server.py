"""本地 Android MCP 入口，只注册明确提供给 Agent 的工具。"""

from inspect import signature

from mcp.server.fastmcp import FastMCP

from .api_tools import get_api, list_models, search_api
from .device_tools import DeviceTools
from .registry import aw_tools
from .manager import DeviceManager


class DeviceMCP(FastMCP):
    def __init__(self, manager: DeviceManager):
        super().__init__("exfw-device")
        actions = DeviceTools(manager)
        self._parameters = {}
        catalog = (list_models, search_api, get_api)
        for tool in (
            *catalog,
            manager.list_devices, manager.connect_device, manager.disconnect_device,
            manager.find_apps, manager.observe, manager.find_elements, manager.get_screenshot,
            *aw_tools(manager),
            actions.click, actions.double_click, actions.long_click, actions.replace_focused_text,
            actions.slide, actions.drag, actions.touch_path, actions.multi_touch,
            actions.pinch_in, actions.pinch_out, actions.unlock,
        ):
            # 避免同一份签名和说明同时出现在文本与结构化回执里。
            if tool in catalog:
                self.add_tool(tool, structured_output=False)
            else:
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
    manager = DeviceManager()
    server = DeviceMCP(manager)
    try:
        server.run(transport="stdio")
    finally:
        manager.disconnect_device(all_devices=True)
