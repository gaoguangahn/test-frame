"""用模拟设备通过真实 stdio 工具协议验证快照和动作，不依赖手机。"""

import asyncio
import sys
import unittest

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ModuleNotFoundError as exc:
    if exc.name != "mcp":
        raise
    raise unittest.SkipTest("需要安装 mcp 可选依赖") from exc


def run_fake_device():
    import numpy as np
    from exfw.mcp import server

    class Phone:
        serial = "fake"
        activity = "Home"

        def top_activity(self):
            return "com.demo", self.activity

        def get_screen_size(self):
            return 200, 400

        def dump_ui_hierarchy(self, compressed):
            assert not compressed
            buttons = ''.join(f'<node clickable="true" text="btn{i}" bounds="[0,0][50,100]"/>'
                              for i in range(41))
            return (f'<hierarchy>{buttons}<node bounds="[0,100][200,400]">'
                    '<node password="true" text="secret" bounds="[0,100][50,200]"/>'
                    '<node text="label" checked="true" bounds="[0,200][100,400]"/>'
                    '</node></hierarchy>')

        def screenshot(self):
            return np.zeros((400, 200, 3), dtype=np.uint8)

        def click(self, point):
            assert point == (25, 50)
            self.activity = "Detail"

        def close(self):
            pass

    server.adb.device_list = lambda: [Phone()]
    server.AdbDriver.connect = lambda serial, prepare: Phone()
    server.main()


class DeviceProtocolTest(unittest.TestCase):
    def test_stdio(self):
        asyncio.run(self.exercise())

    async def exercise(self):
        params = StdioServerParameters(command=sys.executable, args=[__file__])
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(name, **kwargs):
                result = await client.call_tool(name, kwargs)
                self.assertFalse(result.isError, result.content[0].text if result.isError else "")
                return result.structuredContent

            first = await call("connect_device")
            self.assertEqual(len(first["controls"]), 40)
            obs = {"observation_id": first["observation_id"]}
            self.assertEqual((await call("find_elements", **obs, text="secret"))["total"], 0)
            item = (await call("find_elements", **obs, text="label", detail=True))["elements"][0]
            self.assertTrue(item["checked"])
            self.assertEqual((await call("find_elements", **obs, parent_id=item["parent_id"]))["total"], 2)
            image = await client.call_tool("get_screenshot", obs)
            self.assertEqual(image.content[0].type, "image")
            data = await call("click", **obs, element_id="e41")
            self.assertEqual(data["element"]["text"], "btn40")
            self.assertEqual(data["click_point"], [125, 125])
            self.assertEqual((data["before_activity"], data["after_activity"]), ("Home", "Detail"))
            stale = await client.call_tool("click", dict(obs, element_id="e1"))
            self.assertTrue(stale.isError)
            await call("disconnect_device")


if __name__ == "__main__":
    run_fake_device()
