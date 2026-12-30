import logging
from logging import Logger

import numpy as np
import uiautomator2 as u2

from .image_detector import ImageDetector
from .watcher_detector import WatcherDetector


class PopupDetector:
    __case_api__ = "detector"

    def __init__(self, logger: Logger | None = None):
        self.logger = logger or logging.getLogger("exfw.PopupDetector")
        self.watcher_detector = WatcherDetector(self.logger)
        self.image_detector = ImageDetector(self.logger)

    def detect_watcher(self, device: u2.Device, watcher: list[dict] | None = None):
        """按控件规则识别遮挡。

        device 传底层 UIAutomator 对象 device.device，watcher 为规则字典列表。
        例如 [{"text": "跳过", "action": {"type": "click"}}]；action 可指定
        {"type": "click", "target": {"text": "确定"}} 或 {"type": "back"}。
        返回 (动作类型, 坐标)：click 表示点击，back 表示返回，unknown 表示未识别。
        只有 click 时使用坐标，其他动作坐标为 (-1, -1)。检测器只报告结果，由用例决定是否执行。
        识别条件可用现场确认的 text、description 或正则 text_regex、description_regex。
        click 未给 target 时点击识别到的按钮；target 可用 text、description、resourceId 定位其他按钮。
        规则 action.type="cv" 不能单独触发图像处理；图像兜底必须另行提供图片。
        """

        return self.watcher_detector.detect(device=device, watcher=watcher)

    def detect_image(self, image: np.ndarray, scale_factor: float = 1.0):
        """从截图检测关闭叉号。

        image 为 OpenCV 数组，scale_factor 为图片相对原画面的缩放比例。
        返回 (点击坐标或 None, 弹窗分数, 点击分数)；不自动执行点击。
        """

        result = self.image_detector.detect(image=image, scale_factor=scale_factor)
        return result

    def detect(
        self,
        device: u2.Device,
        watcher: list[dict] | None = None,
        image: np.ndarray | None = None,
        scale_factor: float = 1.0,
    ):
        """先匹配规则再检查图片。

        device 传底层 UIAutomator 对象，watcher 为控件规则列表；优先检查规则，
        未识别且提供 image 时再查关闭叉号。scale_factor 为图片相对原画面的缩放比例。
        返回 (动作类型, 坐标)：back/unknown 配 (-1, -1)，click 配 (x, y)。
        只有 click 时使用坐标，由用例决定执行动作。
        原图可用 detector.detect(device.device, watcher=watcher, image=device.screenshot())。
        识别条件可用现场确认的 text、description 或正则 text_regex、description_regex。
        click 未给 target 时点击识别到的按钮；target 可用 text、description、resourceId 定位其他按钮。
        规则 action.type="cv" 不能单独触发图像处理；图像兜底必须另行提供图片。
        """

        result = self.detect_watcher(device=device, watcher=watcher)

        if result[0] != "unknown":
            return result

        if image is not None:
            click_coord, _, _ = self.detect_image(
                image=image, scale_factor=scale_factor
            )
            if click_coord is not None:
                return "click", tuple(click_coord)

        return "unknown", (-1, -1)
