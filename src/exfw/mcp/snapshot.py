"""同一轮观察只采集一次。列表、详细查询和截图共用这一轮的数据。"""

import re

import cv2

from exfw.aw.device.ui_tree import UiNode, node_matcher
from exfw.aw.observation import capture_screen, encode_screen_jpeg, node_selector, read_tree


def _script_ratio(pixel: int, side: int) -> float:
    """UIAutomator2 对比例坐标向下取整，确保同尺寸回放仍落在实际点击的像素内。"""
    ratio = round(pixel / side, 6)
    if int(ratio * side) == pixel and ratio < 1:
        return ratio
    # 保留小数时若落到前一个像素，改用目标像素中心，避免边界 1.0 被解释成 1px。
    return round((pixel + 0.5) / side, 6)


class Snapshot:
    def __init__(self, device, revision):
        self.screen, root, controls = read_tree(device, revision)
        self.nodes = {}
        self.ids = dict(zip(controls, (c.id for c in self.screen.controls), strict=True))
        for index, node in enumerate(root.iter("node"), 1):
            ui = UiNode(node, self.screen.size)
            if ui.bounds is not None:
                key = self.ids.setdefault(node, f"n{index}")
                self.nodes[key] = (node, ui)
        self.image = None
        self.image_error = None
        try:
            # 仅保留本轮已遮挡密码区域的画面，Agent 请求图片时才编码。
            self.image = capture_screen(device, self.screen)
        except Exception as error:
            self.image_error = str(error)

    def describe(self):
        return {**self.screen.describe(), "size_px": self.screen.size,
                "screenshot_available": self.image is not None}

    def screenshot(self, full_size: bool) -> bytes:
        if self.image is None:
            raise ValueError(f"该轮截图不可用，请重新 observe。{self.image_error}")
        if full_size:
            ok, encoded = cv2.imencode(".png", self.image)
            if not ok:
                raise ValueError("PNG 编码失败")
            return encoded.tobytes()
        jpeg, _ = encode_screen_jpeg(self.image, max_edge=1440, quality=85)
        return jpeg

    def normalize(self, point):
        return [round(v * 1000 / side) for v, side in zip(point, self.screen.size)]

    def element(self, key, detail=False):
        if key not in self.nodes:
            raise ValueError("当前观察中没有该元素，请检查 element_id")
        node, ui = self.nodes[key]
        bounds = ui.bounds
        data = {"element_id": key, "bounds": self.normalize(bounds[:2]) + self.normalize(bounds[2:]),
                **node_selector(node)}
        if detail:
            data["parent_id"] = self.ids.get(node.getparent())
            data["child_ids"] = [self.ids[c] for c in node if c in self.ids]
            # 定位字段已由 node_selector 统一命名并遮蔽密码值，其余属性只在详情中展开。
            for attr, value in node.items():
                if not value or attr in ("class", "resource-id", "content-desc", "text", "bounds"):
                    continue
                if value in ("true", "false"):
                    data.setdefault(attr.replace("-", "_"), value == "true")
                elif node.get("password") != "true":
                    data.setdefault(attr, value)
        return data

    def search(self, filters, *, element_id=None, parent_id=None, contains=None, keyword=None,
               detail=False, offset=0, limit=40):
        matches = []
        term = keyword.strip().casefold() if keyword else ""
        try:
            match = node_matcher(textContains=contains, **filters)
        except re.error as error:
            raise ValueError(f"定位正则无效，{error}") from error
        for key, (node, ui) in self.nodes.items():
            if element_id is not None and key != element_id:
                continue
            if parent_id is not None and self.ids.get(node.getparent()) != parent_id:
                continue
            if not match(ui):
                continue
            if term and not any(term in value.casefold() for value in (ui.text, ui.description, ui.resource_id)):
                continue
            matches.append(key)
        result = {"observation_id": self.screen.id, "total": len(matches),
                  "elements": [self.element(k, detail) for k in matches[offset:offset + limit]]}
        if not matches and (term or contains or filters):
            result["hint"] = "本轮可见控件中未匹配。"
            if self.image is not None:
                result["hint"] += "可用 get_screenshot 查看本轮画面。"
            result["hint"] += "滚动或换页后请用新 observation_id 重新查询。"
        return result

    def pixel(self, point):
        """千分坐标映射到本轮屏幕内的像素，边缘 1000 落在最后一个像素。"""
        if not all(0 <= v <= 1000 for v in point):
            raise ValueError("千分坐标两轴都应在 0 到 1000 之间")
        return tuple(min(side - 1, round(v * side / 1000)) for v, side in zip(point, self.screen.size))

    def target(self, element_id, point):
        if (element_id is None) == (point is None):
            raise ValueError("请从 element_id 和 point_1000 中选择一个")
        evidence = {}
        if element_id is not None:
            evidence["element"] = self.element(element_id, True)
            pixel = self.nodes[element_id][1].center
        else:
            pixel = self.pixel(point)
        point = tuple(_script_ratio(px, side) for px, side in zip(pixel, self.screen.size))
        return pixel, {**evidence, "script_args": {"point": point}}
