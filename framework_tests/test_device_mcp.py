"""用模拟设备通过真实 stdio 工具协议验证快照和动作，不依赖手机。"""

import asyncio
import base64
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ModuleNotFoundError as exc:
    if exc.name != "mcp":
        raise
    raise unittest.SkipTest("需要安装 mcp 可选依赖") from exc


def run_fake_device():
    import numpy as np
    from exfw.aw.device.android.capabilities import navigation
    from exfw.mcp import server, session

    class Phone:
        serial = "fake"
        apps = SimpleNamespace(list_packages=lambda: ["com.example.demo", "com.other"])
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
                return ('<hierarchy><node text="亮度" bounds="[0,20][200,80]"/>'
                        '<node text="屏幕刷新率" bounds="[0,90][300,140]"/>'
                        '<node text="更多显示设置" bounds="[0,150][300,200]"/></hierarchy>')
            if self.activity == "Refresh":
                return ('<hierarchy><node text="智能" bounds="[0,20][200,80]"/>'
                        '<node text="标准" bounds="[0,90][200,150]"/></hierarchy>')
            if self.activity == "More":
                return '<hierarchy><node text="屏幕顶部显示" bounds="[0,20][300,80]"/></hierarchy>'
            buttons = ''.join(f'<node clickable="true" text="btn{i}" bounds="[0,0][50,100]"/>'
                              for i in range(41))
            return (f'<hierarchy>{buttons}<node bounds="[0,100][200,400]">'
                    '<node password="true" text="secret" bounds="[0,100][50,200]"/>'
                    '<node text="label" checked="true" bounds="[0,200][100,400]"/>'
                    '</node><node content-desc="护眼选项" resource-id="demo:id/EyeCare" '
                    'bounds="[0,500][400,600]"/><node text="重复" bounds="[0,600][100,680]"/>'
                    '<node text="重复" resource-id="demo:id/second" bounds="[0,680][100,730]"/>'
                    '<node text="组合" resource-id="item" bounds="[0,731][100,760]"/>'
                    '<node text="组合" resource-id="other" bounds="[0,761][100,790]"/>'
                    '<node text="其他" resource-id="item" bounds="[0,791][100,820]"/></hierarchy>')

        def screenshot(self):
            self.captures += 1
            return np.full((2420, 1080, 3), (5, 110, self.captures), dtype=np.uint8)

        def slide(self, *, direction=None, start=None, end=None, **kwargs):
            if direction is None:
                assert (start, end) == ((108, 484), (972, 1936))
            else:
                assert direction.value == "left"
            self.activity = "NextHome"

        def long_click(self, *, point, duration):
            assert point == (540, 2419) and duration == 2
            self.activity = "LongClick"

        def start_pkg(self, *, package_name):
            assert package_name == "com.android.settings"
            self.activity = "com.android.settings.Settings"
            self.first_click = True

        def back(self, *, method):
            assert method == "key"
            if self.activity in ("Refresh", "More"):
                self.activity = "com.android.settings.Settings$DisplaySettingsActivity"
                return
            assert self.activity.endswith("LargeScreenFeaturesActivity")
            self.activity = "com.android.settings.Settings"

        def press(self, key):
            assert key == "home"
            self.activity = "Home"

        def home(self, *, method):
            assert method == "key"
            self.press("home")

        def open_multitask(self, *, method):
            assert method == "swipe"
            self.activity = "Recent"

        def stop_app(self, *, package_name):
            assert package_name == "com.example.demo"
            self.activity = "Home"

        def replace_focused_text(self, *, text):
            assert text == "private input"
            self.activity = "Focused"

        def start_app(self, app_name, max_pages):
            capability = navigation.NavigationCapability(None, self, self)
            capability.start_app(app_name, max_pages)

        def find_element(self, *, text=None, description=None, timeout):
            return "icon" if (text or description) == "示例" else None

        def click(self, point=None, obj=None, text=None, resourceId=None):
            if text in ("屏幕刷新率", "更多显示设置"):
                assert point is None and self.activity.endswith("DisplaySettingsActivity")
                self.activity = "Refresh" if text == "屏幕刷新率" else "More"
                return
            if text == "重复":
                assert point is None and resourceId == "demo:id/second"
                self.activity = "Selected"
                return
            if obj == "icon":
                self.activity = "App"
                return
            if text == "显示和亮度":
                if self.first_click:
                    self.first_click = False
                    self.activity = "com.android.settings.Settings$LargeScreenFeaturesActivity"
                    raise RuntimeError("模拟点击后回执丢失")
                self.activity = "com.android.settings.Settings$DisplaySettingsActivity"
                return
            assert point == (25, 50)
            self.activity = "Detail"

        def close(self):
            pass

    # 跳过动作后的固定等待，保留真实的框架方法、快照和协议传输。
    session.time = SimpleNamespace(sleep=lambda _: None)
    navigation.time = session.time
    session.adb.device_list = lambda: [Phone()]
    session.AdbDriver.connect = lambda serial: Phone()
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
                if isinstance(result.structuredContent, dict):
                    self.assertNotIn("script_method", result.structuredContent)
                return result.structuredContent

            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            self.assertEqual(set(tools), {
                "list_devices", "connect_device", "disconnect_device", "observe", "find_elements",
                "get_screenshot", "find_apps", "click", "long_click", "slide", "replace_focused_text",
                "home", "back", "open_multitask", "start_pkg", "start_app", "stop_app",
            })
            self.assertIn("point_1000", tools["click"].inputSchema["properties"])
            self.assertEqual(tools["start_app"].inputSchema["required"], ["observation_id", "app_name"])
            self.assertIn("direction", tools["slide"].inputSchema["properties"])
            self.assertTrue((await client.call_tool("find_apps", {"keyword": "demo"})).isError)
            first = await call("connect_device")
            self.assertEqual((await call("find_apps", keyword="DEMO"))["packages"], ["com.example.demo"])
            self.assertTrue((await client.call_tool("find_apps", {"keyword": " "})).isError)
            self.assertEqual(len(first["controls"]), 40)
            obs = {"observation_id": first["observation_id"]}
            self.assertEqual((await call("find_elements", **obs, text="secret"))["total"], 0)
            item = (await call("find_elements", **obs, text="label", detail=True))["elements"][0]
            self.assertTrue(item["checked"])
            self.assertEqual(item["locator_candidates"], [{"text": "label"}])
            group = await call("find_elements", **obs, text="组合", detail=True, limit=1)
            self.assertEqual(group["elements"][0]["locator_candidates"], [{"resourceId": "item", "text": "组合"}])
            repeated = await call("find_elements", **obs, text="重复", detail=True)
            self.assertEqual(repeated["elements"][0]["locator_candidates"], [])
            self.assertEqual(repeated["elements"][1]["locator_candidates"], [{"resourceId": "demo:id/second"}])
            children = await call("find_elements", **obs, parent_id=item["parent_id"], detail=True)
            self.assertEqual(children["elements"][0]["locator_candidates"], [])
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
            self.assertTrue((await client.call_tool("dynamic.home_slide", obs)).isError)
            await self.check_screenshots(client, obs)
            data = await call("click", **obs, element_id="e41")
            self.assertEqual(data["args"], {"point": [25, 50]})
            self.assertEqual(data["element"]["text"], "btn40")
            ratio = data["script_args"]["point"]
            self.assertEqual([int(ratio[0] * 1080), int(ratio[1] * 2420)], [25, 50])
            self.assertNotIn("point_px", data)
            self.assertNotIn("click_point", data)
            self.assertTrue((await client.call_tool("get_screenshot", obs)).isError)
            self.assertEqual((data["before_activity"], data["after_activity"]), ("Home", "Detail"))
            stale = await client.call_tool("click", dict(obs, element_id="e1"))
            self.assertTrue(stale.isError)
            obs = {"observation_id": data["after"]["observation_id"]}
            for name, args in [
                ("click", {"text": "重复"}), ("click", {"text": "不存在"}),
                ("click", {"element_id": "e41", "text": "btn40"}),
                ("click", {"point_1000": [10, 1001]}), ("click", {"text": "btn40", "obj": "btn40"}),
                ("back", {"method": "invalid"}), ("slide", {"direction": "left", "times": 0}),
                ("slide", {"direction": "up", "interval": -1}),
                ("slide", {"direction": "up", "times": True}),
                ("slide", {"start_1000": [0, 0]}),
                ("slide", {"direction": "up", "start_1000": [0, 0], "end_1000": [3, 3]}),
                ("start_pkg", {"package_name": "bad name"}), ("shell_cmd", {}),
                ("start_app", {"app_name": " "}), ("start_app", {"app_name": "示例", "typo": 1}),
                ("start_app", {"app_name": "示例", "max_pages": 0}),
                ("replace_focused_text", {"text": False}),
            ]:
                bad = await client.call_tool(name, {**obs, **args})
                self.assertTrue(bad.isError, f"{name} accepted {args}")
            selector = {"text": "重复", "resourceId": "demo:id/second"}
            selected = await call("click", **obs, **selector)
            self.assertEqual(selected["args"], selector)
            self.assertEqual(selected["after_activity"], "Selected")
            self.assertNotIn("script_args", selected)
            obs = {"observation_id": selected["after"]["observation_id"]}
            slide = await call("slide", **obs, direction="left")
            self.assertEqual(slide["after_activity"], "NextHome")
            # 模拟已发出点击却误入折叠屏专区。旧快照失效，可重新观察并回退后继续。
            settings = await call("start_pkg", observation_id=slide["after"]["observation_id"],
                                  package_name="com.android.settings")
            old = {"observation_id": settings["after"]["observation_id"]}
            entry = {"text": "显示和亮度"}
            wrong = await client.call_tool("click", {**old, **entry})
            self.assertTrue(wrong.isError)
            self.assertIn("observe", wrong.content[0].text)
            self.assertTrue((await client.call_tool("back", old)).isError)
            actual = await call("observe")
            self.assertTrue(actual["activity"].endswith("LargeScreenFeaturesActivity"))
            restored = await call("back", observation_id=actual["observation_id"])
            view = await call("click", observation_id=restored["after"]["observation_id"], **entry)
            self.assertEqual(view["action"], "click")
            display = "com.android.settings.Settings$DisplaySettingsActivity"
            self.assertEqual(view["after"]["activity"], display)
            # 两个子页均通过真实选择器进入。只查看选项，不点击选项本身。
            for entry, expected in [("屏幕刷新率", ["智能", "标准"]), ("更多显示设置", ["屏幕顶部显示"])]:
                page = await call("click", text=entry, observation_id=view["after"]["observation_id"])
                items = await call("find_elements", observation_id=page["after"]["observation_id"])
                self.assertEqual([item["text"] for item in items["elements"]], expected)
                view = await call("back", observation_id=page["after"]["observation_id"])
            app = await call("start_app", observation_id=view["after"]["observation_id"], app_name="示例")
            self.assertEqual((app["before_activity"], app["after_activity"]), (display, "App"))
            self.assertEqual(app["args"], {"app_name": "示例", "max_pages": 6})
            receipt = await call("replace_focused_text", observation_id=app["after"]["observation_id"],
                                 text="private input")
            self.assertEqual(receipt["args"], {})
            receipt = await call("long_click", observation_id=receipt["after"]["observation_id"],
                                 point_1000=[500, 1000], duration=2)
            self.assertEqual(receipt["script_args"]["duration"], 2)
            receipt = await call("slide", observation_id=receipt["after"]["observation_id"],
                                 start_1000=[100, 200], end_1000=[900, 800], times=2)
            self.assertEqual(receipt["args"]["start"], [108, 484])
            self.assertEqual(receipt["script_args"]["times"], 2)
            self.assertAlmostEqual(receipt["script_args"]["end"][1], 0.8)
            receipt = await call("open_multitask", observation_id=receipt["after"]["observation_id"],
                                 method="swipe")
            self.assertEqual(receipt["after_activity"], "Recent")
            receipt = await call("stop_app", observation_id=receipt["after"]["observation_id"],
                                 package_name="com.example.demo")
            self.assertEqual(receipt["after_activity"], "Home")
            receipt = await call("home", observation_id=receipt["after"]["observation_id"])
            last = dict(observation_id=receipt["after"]["observation_id"])
            await call("disconnect_device")
            await call("connect_device")
            self.assertTrue((await client.call_tool("home", last)).isError)
            await call("disconnect_device")


class DeviceSessionTest(unittest.TestCase):
    def test_click_round_trip_with_uiautomator(self):
        import uiautomator2 as u2
        from exfw.mcp.snapshot import Snapshot

        snapshot = object.__new__(Snapshot)
        snapshot.screen = SimpleNamespace(size=(1080, 2420))
        phone = Mock()
        phone.window_size.return_value = snapshot.screen.size
        convert = u2.Device.pos_rel2abs.fget(phone)
        for value in range(1001):
            pixel, receipt = snapshot.target(None, (value, 1000 - value))
            point = receipt["script_args"]["point"]
            self.assertTrue(all(0 <= axis < 1 for axis in point))
            self.assertEqual(convert(*point), pixel)

    def test_reuse_and_failed_observation(self):
        from exfw.mcp import session
        from exfw.mcp.device_tools import DeviceTools
        from exfw.aw.device import Direction

        phone = Mock(serial="fake")
        phone.top_activity.return_value = ("demo", "Home")
        phone.get_screen_size.return_value = (1080, 2420)
        phone.dump_ui_hierarchy.return_value = "<hierarchy/>"
        phone.screenshot.side_effect = RuntimeError("no image")
        bridge = session.DeviceSession()
        actions = DeviceTools(bridge)
        with (
            patch.object(bridge, "list_devices", return_value=["fake"]),
            patch.object(session.AdbDriver, "connect", return_value=phone) as connect,
            patch.object(session, "time"),
        ):
            bridge.connect_device()
            first = bridge.connect_device()
            point = actions.long_click(first["observation_id"], point_1000=(500, 1000), duration=2)
            phone.long_click.assert_called_once_with(point=(540, 2419), duration=2)
            self.assertEqual(point["args"], {"point": (540, 2419), "duration": 2})
            self.assertEqual(point["script_args"]["duration"], 2)
            self.assertLess(point["script_args"]["point"][1], 1)
            move = actions.slide(point["after"]["observation_id"], direction=Direction.LEFT, times=3)
            phone.slide.assert_called_once_with(direction=Direction.LEFT, times=3, steps=10, interval=1.0)
            phone.top_activity.side_effect = RuntimeError("offline")
            old_id = move["after"]["observation_id"]
            result = actions.home(old_id)
            self.assertIn("observation_error", result)
            with self.assertRaises(ValueError):
                actions.home(old_id)
            phone.home.assert_called_once()
            bridge.disconnect_device()
            connect.assert_called_once_with("fake")
            phone.close.assert_called_once()

    def test_focused_input(self):
        from exfw.aw.device import AdbDriver
        from exfw.aw.device.android.capabilities.ui import UiCapability
        from exfw.mcp.device_tools import DeviceTools
        from exfw.mcp.session import DeviceSession

        driver = object.__new__(AdbDriver)
        focused = Mock()
        driver.ui = UiCapability(SimpleNamespace(device=focused, logger=Mock()))
        session = DeviceSession()
        session.device = driver
        with patch.object(session, "observe", return_value={"activity": "Demo"}), patch("exfw.mcp.session.time"):
            for text in ["Hello 123", "中文", "a & b", ""]:
                screen = SimpleNamespace(id="obs_1", activity="Demo", package="demo")
                session.snapshot = SimpleNamespace(screen=screen)
                result = DeviceTools(session).replace_focused_text("obs_1", text=text)
                focused.assert_called_with(focused=True)
                focused.return_value.set_text.assert_called_with(text, timeout=3)
                self.assertEqual(result["args"], {})
        focused.shell.assert_not_called()


if __name__ == "__main__":
    run_fake_device()
