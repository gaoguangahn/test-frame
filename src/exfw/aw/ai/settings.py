"""设备 AI 的执行配置和模型连接配置。"""

from __future__ import annotations

import configparser
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .runtime.contracts import AgentError

_DEFAULT_CONFIG_PATH = Path(__file__).with_name("ai.ini")


@dataclass(frozen=True)
class AgentSettings:
    path: Path
    config: configparser.ConfigParser = field(repr=False)
    summary_interval: int
    cache_enabled: bool

    @classmethod
    def load(cls) -> AgentSettings:
        override = os.environ.get("EXFW_AI_CONFIG")
        path = Path(override) if override else _DEFAULT_CONFIG_PATH
        parser = configparser.ConfigParser(interpolation=None)
        try:
            with path.open(encoding="utf-8-sig") as source:
                parser.read_file(source)
        except FileNotFoundError:
            raise AgentError(f"找不到设备 AI 配置 {path}，可用 EXFW_AI_CONFIG 指定") from None
        except (OSError, configparser.Error, ValueError):
            raise AgentError(f"AI 配置无效，请检查 {path} 的 INI 格式") from None
        try:
            interval = parser.getint("execution", "summary_interval", fallback=8)
            if interval < 0:
                raise ValueError
        except ValueError:
            raise AgentError(f"{path} 的 execution.summary_interval 应为非负整数") from None
        try:
            cache_enabled = parser.getboolean("cache", "enabled", fallback=False)
        except ValueError:
            raise AgentError(f"{path} 的 cache.enabled 应为布尔值") from None
        return cls(path, parser, interval, cache_enabled)


@dataclass(frozen=True)
class ModelConfig:
    name: str
    model: str
    endpoint: str
    supports_vision: bool
    headers: dict[str, str] = field(repr=False)
    extra_body: dict[str, Any] = field(repr=False)

    @classmethod
    def load(cls, name: str | None, *, settings: AgentSettings) -> ModelConfig:
        parser = settings.config
        try:
            name = name or os.environ.get("EXFW_AI_MODEL") or parser.get("models", "default")
            entry = parser[name]
            model = entry["model"].strip()
            endpoint = entry["base_url"].strip().rstrip("/")
            url = urlsplit(endpoint)
            if not model or url.scheme not in {"http", "https"} or not url.hostname:
                raise ValueError("无效模型或地址")
            if url.query or url.fragment or url.username or url.path.endswith("/responses"):
                raise ValueError("需要 Chat Completions 地址")
            if not url.path.endswith("/chat/completions"):
                endpoint += "/chat/completions"

            if not entry.getboolean("supports_tool_calling", fallback=True):
                raise AgentError(f"模型 {name} 未启用 Tool Calling")
            extra = json.loads(entry.get("extra_body", "{}"))
            if not isinstance(extra, dict):
                raise ValueError("extra_body 必须是 JSON 对象")
            headers = {}
            for option, header, prefix in (
                ("api_key_env", "Authorization", "Bearer "),
                ("employee_no_env", "x-cm-employee-no", ""),
            ):
                variable = entry.get(option, "").strip()
                if variable:
                    value = os.environ.get(variable)
                    if not value:
                        hint = "，直接填写 Key 时请用 api_key" if option == "api_key_env" else ""
                        raise AgentError(f"模型 {name} 未设置 {option} 指定的环境变量{hint}")
                    headers[header] = prefix + value
            if "Authorization" not in headers and (api_key := entry.get("api_key", "").strip()):
                headers["Authorization"] = f"Bearer {api_key}"
            return cls(name, model, endpoint, entry.getboolean("supports_vision", fallback=False), headers, extra)
        except (KeyError, configparser.Error, ValueError):
            raise AgentError(f"AI 模型配置无效，请检查 {settings.path} 的默认模型、地址和配置字段") from None
