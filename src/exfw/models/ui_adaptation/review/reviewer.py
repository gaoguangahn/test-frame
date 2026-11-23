"""用审核模型逐张检查截图。"""

import base64
import json
from collections.abc import Iterable
from pathlib import Path

import cv2
import numpy as np

from exfw.aw.ai.observation import encode_screen_jpeg
from exfw.common.llm import LLMClient, build_image_message

from .config import load_review_config

MAX_REVIEW_EDGE = 1080


class ImageReviewer:
    def __init__(self, model: str | None = None):
        self.model_name, config = load_review_config(model)
        self.rules = Path(__file__).with_name("rules.md").read_text(encoding="utf-8")
        self.client = LLMClient(config)

    def review(self, path: Path) -> dict:
        row = {"image": path.as_posix()}
        try:
            preview = path.read_bytes()
            image = cv2.imdecode(np.frombuffer(preview, dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("图片无法解码")
            if not preview.startswith(b"\xff\xd8") or max(image.shape[:2]) > MAX_REVIEW_EDGE:
                preview, _ = encode_screen_jpeg(image, max_edge=MAX_REVIEW_EDGE, quality=90)
        except (OSError, ValueError, cv2.error) as exc:
            return row | {"error": str(exc)}

        response = self.client.chat([
            {"role": "system", "content": self.rules},
            {"role": "user", "content": [
                build_image_message(base64.b64encode(preview).decode("ascii"), mime="image/jpeg"),
            ]},
        ])
        if response.error:
            return row | {"error": response.error}
        try:
            return row | _read_verdict(response.text)
        except ValueError as exc:
            error = str(exc)
            choices = (response.raw or {}).get("choices")
            if choices and choices[0].get("finish_reason") == "length":
                error += "（达到输出长度上限）"
            return row | {"error": error}


def _read_verdict(text: str) -> dict[str, str]:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("审核回复正文为空")
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.partition("\n")[2].removesuffix("```").strip()
    try:
        item = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"审核回复 JSON 无效（行 {exc.lineno}，列 {exc.colno}）") from None
    if not isinstance(item, dict):
        raise ValueError("审核回复应为 JSON 对象")
    verdict = item.get("verdict")
    reason = item.get("reason")
    if verdict == "ok":
        return {"verdict": verdict}
    if verdict in ("issue", "suspected") and isinstance(reason, str) and reason.strip():
        return {"verdict": verdict, "reason": reason.strip()}
    raise ValueError("审核结论无效或缺少原因")


def review_images(paths: Iterable[str | Path], *, model: str | None = None) -> list[dict]:
    """离线逐张审核选中的截图，按输入顺序返回结果。"""
    reviewer = ImageReviewer(model)
    return [reviewer.review(Path(path)) for path in paths]
