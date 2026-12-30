"""保留原通用等待器的导入路径和模板匹配参数。"""

import cv2

from .page_waiter import PageWaiter, Verifier, VerifyFailedHandler

__all__ = ["CommonWaiter", "Verifier", "VerifyFailedHandler"]


class CommonWaiter(PageWaiter):
    """旧用例沿用线性插值和 0.7 内部缩放，新用例直接使用 PageWaiter。"""

    _template_interpolation = cv2.INTER_LINEAR
    _template_downscale = 0.7
