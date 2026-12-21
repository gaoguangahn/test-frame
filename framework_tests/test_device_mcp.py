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

        def slide(self, *, direction, **kwargs):
            assert direction.value == "left"
            self.activity = "NextHome"

        def start_pkg(self, package_name):
            assert package_name == "com.android.settings"
            self.activity = "com.android.settings.Settings"
            self.first_click = True

        def back(self):
            if self.activity in ("Refresh", "More"):
                self.activity = "com.android.settings.Settings$DisplaySettingsActivity"
                return
            assert self.activity.endswith("LargeScreenFeaturesActivity")
            self.activity = "com.android.settings.Settings"

        def press(self, key):
            assert key == "home"
            self.activity = "Home"

        def find_element(self, *, text, timeout):
            return {"示例": "icon"}.get(text)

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

            tools = await client.list_tools()
            self.assertEqual({tool.name for tool in tools.tools}, {
                "list_devices", "connect_device", "disconnect_device", "observe", "find_elements",
                "get_screenshot", "list_actions", "call_action", "find_apps",
            })
            shared = {a["action"] for a in (await call("list_actions", model="generic"))["actions"]}
            self.assertEqual(shared, {"device." + name for name in (
                "click", "long_click", "slide", "back", "home", "open_multitask",
                "start_pkg", "stop_app", "replace_focused_text",
            )})
            actions = (await call("list_actions", model="dynamic"))["actions"]
            methods = {item["action"]: item for item in actions}
            self.assertTrue(shared.issubset(methods))
            self.assertEqual(methods["dynamic.swipe"]["script_method"], "self.device.swipe")
            launch = methods["dynamic.start_app"]
            self.assertEqual(launch["script_method"], "self.device.start_app")
            self.assertEqual(launch["parameters"]["required"], ["app_name"])
            display_methods = (await call("list_actions", model="display"))["actions"]
            self.assertEqual({item["action"] for item in display_methods}, shared)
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
            unknown = await client.call_tool("call_action", dict(obs, action="device.press_home"))
            self.assertTrue(unknown.isError)
            for hint in ("list_actions", "device.home", "dynamic.start_app"):
                self.assertIn(hint, unknown.content[0].text)
            await self.check_screenshots(client, obs)
            data = await call("call_action", **obs, action="device.click", args={"element_id": "e41"})
            self.assertEqual(data["args"], {"point": [25, 50]})
            self.assertEqual(data["element"]["text"], "btn40")
            ratio = data["script_args"]["point"]
            self.assertEqual([int(ratio[0] * 1080), int(ratio[1] * 2420)], [25, 50])
            self.assertNotIn("point_px", data)
            self.assertNotIn("click_point", data)
            self.assertTrue((await client.call_tool("get_screenshot", obs)).isError)
            self.assertEqual((data["before_activity"], data["after_activity"]), ("Home", "Detail"))
            stale = await client.call_tool("call_action", dict(obs, action="device.click", args={"element_id": "e1"}))
            self.assertTrue(stale.isError)
            obs = {"observation_id": data["after"]["observation_id"]}
            for action, args in [
                ("device.click", {"text": "重复"}), ("device.click", {"text": "不存在"}),
                ("device.click", {"element_id": "e41", "text": "btn40"}),
                ("device.click", {"point_1000": [10, 1001]}), ("device.click", {"obj": "btn40"}),
                ("device.back", {"method": "invalid"}), ("device.slide", {"direction": "left", "times": 0}),
                ("device.slide", {"direction": "up", "interval": -1}),
                ("device.start_pkg", {"package_name": "bad name"}), ("device.shell_cmd", {}),
                ("dynamic.shell_cmd", {}), ("dynamic.start_app", {"typo": "a"}),
                ("dynamic.home_slide", {"direction": "typo"}),
                ("device.replace_focused_text", {"text": False}),
            ]:
                bad = await client.call_tool("call_action", dict(obs, action=action, args=args))
                self.assertTrue(bad.isError)
            selector = {"text": "重复", "resourceId": "demo:id/second"}
            selected = await call("call_action", **obs, action="device.click", args=selector)
            self.assertEqual(selected["args"], selector)
            self.assertEqual(selected["after_activity"], "Selected")
            self.assertNotIn("script_args", selected)
            obs = {"observation_id": selected["after"]["observation_id"]}
            slide = await call("call_action", **obs, action="dynamic.home_slide", args={"direction": "left"})
            self.assertEqual(slide["after_activity"], "NextHome")
            # 模拟已发出点击却误入折叠屏专区。旧快照失效，可重新观察并回退后继续。
            settings = await call("call_action", observation_id=slide["after"]["observation_id"],
                                  action="device.start_pkg", args={"package_name": "com.android.settings"})
            old = {"observation_id": settings["after"]["observation_id"]}
            entry = {"action": "device.click", "args": {"text": "显示和亮度"}}
            wrong = await client.call_tool("call_action", {**old, **entry})
            self.assertTrue(wrong.isError)
            self.assertIn("observe", wrong.content[0].text)
            self.assertTrue((await client.call_tool("call_action", dict(old, action="device.back"))).isError)
            actual = await call("observe")
            self.assertTrue(actual["activity"].endswith("LargeScreenFeaturesActivity"))
            restored = await call("call_action", action="device.back", observation_id=actual["observation_id"])
            view = await call("call_action", observation_id=restored["after"]["observation_id"], **entry)
            self.assertEqual(view["script_method"], "self.device.click")
            display = "com.android.settings.Settings$DisplaySettingsActivity"
            self.assertEqual(view["after"]["activity"], display)
            # 两个子页均通过真实选择器进入。只查看选项，不点击选项本身。
            for entry, expected in [("屏幕刷新率", ["智能", "标准"]), ("更多显示设置", ["屏幕顶部显示"])]:
                page = await call("call_action", action="device.click", args={"text": entry},
                                  observation_id=view["after"]["observation_id"])
                items = await call("find_elements", observation_id=page["after"]["observation_id"])
                self.assertEqual([item["text"] for item in items["elements"]], expected)
                view = await call("call_action", action="device.back", observation_id=page["after"]["observation_id"])
            app = await call("call_action", observation_id=view["after"]["observation_id"],
                             action="dynamic.start_app", args={"app_name": "示例"})
            self.assertEqual((app["before_activity"], app["after_activity"]), (display, "App"))
            self.assertEqual(app["args"], {"app_name": "示例"})
            last = dict(observation_id=app["after"]["observation_id"], action="dynamic.home_search_slide")
            await call("disconnect_device")
            await call("connect_device")
            self.assertTrue((await client.call_tool("call_action", last)).isError)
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
        from exfw.aw.device import Direction

        phone = Mock(serial="fake")
        phone.top_activity.return_value = ("demo", "Home")
        phone.get_screen_size.return_value = (1080, 2420)
        phone.dump_ui_hierarchy.return_value = "<hierarchy/>"
        phone.screenshot.side_effect = RuntimeError("no image")
        bridge = session.DeviceSession()
        with (
            patch.object(bridge, "list_devices", return_value=["fake"]),
            patch.object(session.AdbDriver, "connect", return_value=phone) as connect,
            patch.object(session, "time"),
        ):
            bridge.connect_device()
            first = bridge.connect_device()
            point = bridge.call_action(first["observation_id"], "device.long_click",
                                       {"point_1000": [500, 1000], "duration": 2})
            phone.long_click.assert_called_once_with(point=(540, 2419), duration=2)
            self.assertEqual(point["args"], {"point": (540, 2419), "duration": 2})
            self.assertEqual(point["script_args"]["duration"], 2)
            self.assertLess(point["script_args"]["point"][1], 1)
            move = bridge.call_action(point["after"]["observation_id"], "device.slide",
                                      {"direction": "left", "times": 3})
            phone.slide.assert_called_once_with(direction=Direction.LEFT, times=3)
            move = bridge.call_action(move["after"]["observation_id"], "dynamic.swipe",
                                      {"direction": "up", "times": 2})
            self.assertIs(phone.slide.call_args.kwargs["direction"], Direction.UP)
            phone.top_activity.side_effect = RuntimeError("offline")
            old_id = move["after"]["observation_id"]
            result = bridge.call_action(old_id, "device.home")
            self.assertIn("observation_error", result)
            with self.assertRaises(ValueError):
                bridge.call_action(old_id, "device.home")
            phone.home.assert_called_once()
            bridge.disconnect_device()
            connect.assert_called_once_with("fake", prepare=False)
            phone.close.assert_called_once()

    def test_focused_input(self):
        from exfw.aw.device import AdbDriver
        from exfw.aw.device.android.capabilities.ui import UiCapability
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
                result = session.call_action("obs_1", "device.replace_focused_text", {"text": text})
                focused.assert_called_with(focused=True)
                focused.return_value.set_text.assert_called_with(text, timeout=3)
                self.assertEqual(result["args"], {})
        focused.shell.assert_not_called()


if __name__ == "__main__":
    run_fake_device()
