"""保存失败当时的前台、控件树和截图，不改变页面或重新连接设备。"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2

from exfw.aw.observation import visible_bounds

log = logging.getLogger(__name__)


def capture_scene(device, directory: Path, role: str, phase: str) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    scene = dict(role=role, phase=phase, captured_at=datetime.now(timezone.utc).isoformat())
    errors = {}

    def failed(part, error):
        errors[part] = type(error).__name__
        log.warning("调试现场 %s 的 %s 采集失败：%s", role, part, type(error).__name__)

    try:
        scene["package"], scene["activity"] = device.top_activity()
    except Exception as error:
        failed("foreground", error)

    # 保留完整层级。无法确认密码区域时宁可缺图，也不写入未遮挡的截图。
    root = None
    try:
        root = ET.fromstring(device.dump_ui_hierarchy(compressed=False))
        if root.tag != "hierarchy" or root.find(".//node") is None:
            root = None
            raise ValueError("无有效控件树")
        for node in root.iter("node"):
            if node.get("password") == "true":
                for key in ("text", "content-desc", "hint"):
                    node.attrib.pop(key, None)
        ET.ElementTree(root).write(directory / "hierarchy.xml", encoding="utf-8", xml_declaration=True)
        scene["hierarchy"] = "hierarchy.xml"
    except Exception as error:
        failed("hierarchy", error)

    if root is not None:
        try:
            size = device.get_screen_size()
            scene["screen_size"] = size
            image = device.screenshot()
            if image.shape[:2] != (size[1], size[0]):
                raise ValueError("截图尺寸不一致")
            for node in root.iter("node"):
                if node.get("password") != "true" or node.get("visible-to-user") == "false":
                    continue
                bounds = visible_bounds(node, size)
                if not bounds:
                    raise ValueError("密码区域坐标不可用")
                x1, y1, x2, y2 = bounds
                image[y1:y2, x1:x2] = 0
            ok, encoded = cv2.imencode(".png", image)
            if not ok:
                raise ValueError("无法编码截图")
            (directory / "screenshot.png").write_bytes(encoded.tobytes())
            scene["screenshot"] = "screenshot.png"
        except Exception as error:
            failed("screenshot", error)

    if errors:
        scene["errors"] = errors
    (directory / "scene.json").write_text(json.dumps(scene, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("调试现场：%s", directory)
    return scene
