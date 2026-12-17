"""同一轮观察只采集一次。列表、详细查询和截图共用这一轮的数据。"""

from exfw.aw.observation import capture_screen, encode_screen_jpeg, read_tree, visible_bounds


class Snapshot:
    def __init__(self, device, revision):
        self.screen, root, controls = read_tree(device, revision)
        self.nodes = {}
        self.ids = dict(zip(controls, (c.id for c in self.screen.controls), strict=True))
        for index, node in enumerate(root.iter("node"), 1):
            bounds = visible_bounds(node, self.screen.size)
            if bounds:
                key = self.ids.setdefault(node, f"n{index}")
                self.nodes[key] = (node, bounds)
        self.jpeg = None
        self.image_error = None
        try:
            image = capture_screen(device, self.screen)
            self.jpeg, _ = encode_screen_jpeg(image, max_edge=1440, quality=85)
        except Exception as error:
            self.image_error = str(error)

    def describe(self):
        return {**self.screen.describe(), "size_px": self.screen.size,
                "screenshot_available": self.jpeg is not None}

    def normalize(self, point):
        return [round(v * 1000 / side) for v, side in zip(point, self.screen.size)]

    def element(self, key, detail=False):
        if key not in self.nodes:
            raise ValueError("当前观察中没有该元素，请检查 element_id")
        node, bounds = self.nodes[key]
        data = {"element_id": key, "bounds": self.normalize(bounds[:2]) + self.normalize(bounds[2:])}
        for name, attr in (("text", "text"), ("description", "content-desc"),
                           ("resource_id", "resource-id"), ("class_name", "class")):
            if node.get(attr) and not (name == "text" and node.get("password") == "true"):
                data[name] = node.get(attr)
        if detail:
            data["parent_id"] = self.ids.get(node.getparent())
            data["child_ids"] = [self.ids[c] for c in node if c in self.ids]
            for attr in ("enabled", "clickable", "long-clickable", "scrollable", "checkable",
                         "checked", "selected", "focused", "focusable", "editable", "password"):
                if attr in node.attrib:
                    data[attr.replace("-", "_")] = node.get(attr) == "true"
        return data

    def search(self, filters, contains, detail, offset, limit):
        matches = []
        for key in self.nodes:
            if filters.get("element_id") and key != filters["element_id"]:
                continue
            item = self.element(key, detail or filters.get("parent_id") is not None)
            if any(value is not None and item.get(k) != value for k, value in filters.items()):
                continue
            if contains and contains not in item.get("text", ""):
                continue
            matches.append(key)
        return {"observation_id": self.screen.id, "total": len(matches),
                "elements": [self.element(k, detail) for k in matches[offset:offset + limit]]}

    def target(self, element_id, point):
        if (element_id is None) == (point is None):
            raise ValueError("element_id 和 point 必须且只能提供一个")
        evidence = {}
        if element_id is not None:
            evidence["element"] = self.element(element_id, True)
            _, (x1, y1, x2, y2) = self.nodes[element_id]
            pixel = ((x1 + x2) // 2, (y1 + y2) // 2)
        else:
            if not all(0 <= v <= 1000 for v in point):
                raise ValueError("point 两轴都应在 0 到 1000 之间")
            pixel = tuple(min(side - 1, round(v * side / 1000))
                          for v, side in zip(point, self.screen.size))
        return pixel, {**evidence, "click_point": self.normalize(pixel), "point_px": pixel}
