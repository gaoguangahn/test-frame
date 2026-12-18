"""本地 Android MCP 入口，只注册明确提供给 Agent 的工具。"""

from mcp.server.fastmcp import FastMCP

from .actions import list_actions
from .session import DeviceSession


def main():
    server = FastMCP("exfw-device")
    session = DeviceSession()
    for tool in (session.list_devices, session.connect_device, session.disconnect_device,
                 list_actions, session.call_action,
                 session.observe, session.find_elements, session.get_screenshot,
                 session.click, session.long_click, session.input_text, session.swipe,
                 session.start_pkg, session.stop_app, session.home, session.back, session.open_multitask):
        server.add_tool(tool)
    try:
        server.run(transport="stdio")
    finally:
        session.disconnect_device()
