"""截图审核只使用本模块的本地模型配置。"""

import configparser
import json
from pathlib import Path

from exfw.common.llm import LLMConfig


def load_review_config(alias: str | None = None) -> tuple[str, LLMConfig]:
    path = Path(__file__).with_name("review_model.ini")
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8-sig") as stream:
            parser.read_file(stream)
        alias = alias or parser["models"]["default"]
        entry = parser[alias]
        endpoint = entry["base_url"].strip().rstrip("/")
        model = entry["model"].strip()
        if not model or not endpoint.startswith(("https://", "http://")):
            raise ValueError
        if not endpoint.endswith("/chat/completions"):
            endpoint += "/chat/completions"
        extra = json.loads(entry.get("extra_body", "{}"))
        if not isinstance(extra, dict):
            raise ValueError
        extra.setdefault("response_format", {"type": "json_object"})
        key = entry.get("api_key", "").strip()
        return alias, LLMConfig(
            base_url=endpoint, model=model, headers={"Authorization": f"Bearer {key}"} if key else {},
            temperature=None, top_p=None, max_tokens=4096,
            extra_body={k: v for k, v in extra.items() if k not in {"tools", "tool_choice"}},
        )
    except FileNotFoundError:
        raise ValueError(f"找不到截图审核模型配置 {path}") from None
    except (KeyError, ValueError, configparser.Error):
        raise ValueError(f"截图审核配置无效，请检查 {path} 的模型别名、地址和 extra_body") from None
