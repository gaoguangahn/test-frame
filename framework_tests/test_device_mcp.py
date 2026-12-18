"""用模拟设备通过真实 stdio 工具协议验证快照和动作，不依赖手机。"""

import asyncio
import base64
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
    from exfw.mcp import server, session

    class Phone:
        serial = "fake"
        activity = "Home"
        captures = 0

        def top_activity(self):
            if self.activity.startswith("com.android.settings"):
                return "com.android.settings", self.activity
            return "com.demo", self.activity

        def get_screen_size(self):
            return 1080, 2420

        def dump_ui_hierarchy(self, compressed):
            assert not compressed
            if self.activity == "com.android.settings.Settings":
                return '<hierarchy><node text="显示和亮度" bounds="[0,20][200,80]"/></hierarchy>'
            if self.activity.endswith("LargeScreenFeaturesActivity"):
                return '<hierarchy><node text="折叠屏专区" bounds="[0,20][200,80]"/></hierarchy>'
            if self.activity.endswith("DisplaySettingsActivity"):
                return '<hierarchy><node text="亮度" bounds="[0,20][200,80]"/></hierarchy>'
            buttons = ''.join(f'<node clickable="true" text="btn{i}" bounds="[0,0][50,100]"/>'
                              for i in range(41))
            return (f'<hierarchy>{buttons}<node bounds="[0,100][200,400]">'
                    '<node password="true" text="secret" bounds="[0,100][50,200]"/>'
                    '<node text="label" checked="true" bounds="[0,200][100,400]"/>'
                    '</node><node content-desc="护眼选项" resource-id="demo:id/EyeCare" '
                    'bounds="[0,500][400,600]"/></hierarchy>')

        def screenshot(self):
            self.captures += 1
            return np.full((2420, 1080, 3), (5, 110, self.captures), dtype=np.uint8)

        def slide(self, *, direction, **kwargs):
            assert direction.value == "left"
            self.activity = "NextHome"

        def start_pkg(self, package):
            assert package == "com.android.settings"
            self.activity = "com.android.settings.Settings"

        def start_intent(self, action):
            assert action == "android.settings.DISPLAY_SETTINGS"
            self.activity = "com.android.settings.Settings$DisplaySettingsActivity"

        def back(self):
            assert self.activity.endswith("LargeScreenFeaturesActivity")
            self.activity = "com.android.settings.Settings"

        def press(self, key):
            assert key == "home"
            self.activity = "Home"

        def find_element(self, *, text, timeout):
            return {"示例": "icon"}.get(text)

        def click(self, point=None, obj=None, text=None):
            if obj == "icon":
                self.activity = "App"
                return
            if text == "显示和亮度":
                self.activity = "com.android.settings.Settings$LargeScreenFeaturesActivity"
                return
            assert point == (25, 50)
            self.activity = "Detail"

        def close(self):
            pass

    session.adb.device_list = lambda: [Phone()]
    session.AdbDriver.connect = lambda serial, prepare: Phone()
    server.main()


class DeviceProtocolTest(unittest.TestCase):
    def test_stdio(self):
        asyncio.run(self.exercise())

    async def check_screenshots(self, client, obs):
        import cv2
        import numpy as np

        for options, mime, shape in [({}, "image/jpeg", (1440, 643)),
                                     ({"full_size": True}, "image/png", (2420, 1080))]:
            image = (await client.call_tool("get_screenshot", {**obs, **options})).content[0]
            self.assertEqual(image.type, "image")
            self.assertEqual(image.mimeType, mime)
            raw = np.frombuffer(base64.b64decode(image.data), np.uint8)
            frame = cv2.imdecode(raw, cv2.IMREAD_COLOR)
            self.assertEqual(frame.shape[:2], shape)
            if options:
                # 若重新抓取，最后一个通道将变为 2。
                self.assertEqual(frame[0, 0].tolist(), [5, 110, 1])
                self.assertFalse(frame[100:200, :50].any())
            else:
                self.assertLessEqual(int(frame[90, 15].max()), 5)

    async def exercise(self):
        params = StdioServerParameters(command=sys.executable, args=[__file__])
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(name, **kwargs):
                result = await client.call_tool(name, kwargs)
                self.assertFalse(result.isError, result.content[0].text if result.isError else "")
                return result.structuredContent

            actions = (await call("list_actions", model="dynamic"))["actions"]
            methods = {item["action"]: item for item in actions}
            launch = methods["dynamic.start_app"]
            self.assertEqual(launch["script_method"], "self.device.start_app")
            self.assertEqual(launch["parameters"]["required"], ["app_name"])
            self.assertNotIn("display.open_display_settings", methods)
            first = await call("connect_device")
            self.assertEqual(len(first["controls"]), 40)
            obs = {"observation_id": first["observation_id"]}
            self.assertEqual((await call("find_elements", **obs, text="secret"))["total"], 0)
            item = (await call("find_elements", **obs, text="label", detail=True))["elements"][0]
            self.assertTrue(item["checked"])
            self.assertEqual((await call("find_elements", **obs, parent_id=item["parent_id"]))["total"], 2)
            self.assertEqual((await call("find_elements", **obs, keyword="secret"))["total"], 0)
            miss = await call("find_elements", **obs, text_contains="护眼")
            self.assertEqual(miss["total"], 0)
            self.assertIn("get_screenshot", miss["hint"])
            desc = await call("find_elements", **obs, keyword="护眼")
            resource = await call("find_elements", **obs, keyword="eyecare")
            self.assertEqual(desc["total"], 1)
            self.assertEqual(desc["elements"], resource["elements"])
            self.assertEqual((await call("find_elements", **obs, keyword="BTN40"))["total"], 1)
            self.assertEqual((await call("find_elements", **obs, keyword="护眼", text="label"))["total"], 0)
            await self.check_screenshots(client, obs)
            data = await call("click", **obs, element_id="e41")
            self.assertEqual(data["element"]["text"], "btn40")
            self.assertEqual(data["click_point"], [23, 21])
            self.assertTrue((await client.call_tool("get_screenshot", obs)).isError)
            self.assertEqual((data["before_activity"], data["after_activity"]), ("Home", "Detail"))
            stale = await client.call_tool("click", dict(obs, element_id="e1"))
            self.assertTrue(stale.isError)
            obs = {"observation_id": data["after"]["observation_id"]}
            for action, args in [
                ("dynamic.shell_cmd", {}), ("dynamic.start_app", {"typo": "a"}),
                ("dynamic.home_slide", {"direction": "typo"}),
                ("display.set_auto_brightness", {"enabled": "false"}),
            ]:
                bad = await client.call_tool("call_action", dict(obs, action=action, args=args))
                self.assertTrue(bad.isError)
            slide = await call("call_action", **obs, action="dynamic.home_slide", args={"direction": "left"})
            self.assertEqual(slide["after_activity"], "NextHome")
            # 模拟已发出点击却误入折叠屏专区。旧快照失效，可重新观察并回退后继续。
            action = "display.open_display_settings"
            old = {"observation_id": slide["after"]["observation_id"]}
            wrong = await client.call_tool("call_action", dict(old, action=action, args={"via_ui": True}))
            self.assertTrue(wrong.isError)
            self.assertIn("LargeScreenFeaturesActivity", wrong.content[0].text)
            self.assertTrue((await client.call_tool("back", old)).isError)
            actual = await call("observe")
            self.assertTrue(actual["activity"].endswith("LargeScreenFeaturesActivity"))
            restored = await call("back", observation_id=actual["observation_id"])
            view = await call("call_action", observation_id=restored["after"]["observation_id"],
                              action="display.open_display_settings")
            self.assertEqual(view["script_method"], "self.display.open_display_settings")
            display = "com.android.settings.Settings$DisplaySettingsActivity"
            self.assertEqual(view["after"]["activity"], display)
            app = await call("call_action", observation_id=view["after"]["observation_id"],
                             action="dynamic.start_app", args={"app_name": "示例"})
            self.assertEqual((app["before_activity"], app["after_activity"]), (display, "App"))
            self.assertEqual(app["args"], {"app_name": "示例"})
            last = dict(observation_id=app["after"]["observation_id"], action="dynamic.home_search_slide")
            await call("disconnect_device")
            await call("connect_device")
            self.assertTrue((await client.call_tool("call_action", last)).isError)
            await call("disconnect_device")


if __name__ == "__main__":
    run_fake_device()
