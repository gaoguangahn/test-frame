"""按模型别名加载本地配置，并调用 OpenAI 兼容的工具接口。"""

from __future__ import annotations

import configparser
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests

from .contracts import AgentError, ModelTurn

_DEFAULT_CONFIG_PATH = Path(__file__).with_name("agent_model.ini")


@dataclass(frozen=True)
class AgentSettings:
    path: Path
    config: configparser.ConfigParser = field(repr=False)

    @classmethod
    def load(cls) -> AgentSettings:
        override = os.environ.get("EXFW_AI_CONFIG")
        path = Path(override) if override else _DEFAULT_CONFIG_PATH
        parser = configparser.ConfigParser(interpolation=None)
        try:
            with path.open(encoding="utf-8-sig") as source:
                parser.read_file(source)
            return cls(path, parser)
        except FileNotFoundError:
            raise AgentError(f"找不到 AI 模型配置 {path}，可用 EXFW_AI_CONFIG 指定") from None
        except (OSError, configparser.Error, ValueError):
            raise AgentError(f"AI 配置无效，请检查 {path} 的 INI 格式") from None


@dataclass(frozen=True)
class ModelConfig:
    name: str
    model: str
    endpoint: str
    supports_vision: bool
    headers: dict[str, str] = field(repr=False)
    extra_body: dict[str, Any] = field(repr=False)

    @classmethod
    def load(cls, name: str | None = None, *, settings: AgentSettings | None = None) -> ModelConfig:
        settings = settings or AgentSettings.load()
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


class ChatModel:
    def __init__(self, config: ModelConfig):
        self.config = config
        self._session = requests.Session()

    def __enter__(self) -> ChatModel:
        return self

    def __exit__(self, *_exc: object) -> None:
        self._session.close()

    def complete(self, messages: list[dict], tools: list[dict], *, timeout: float) -> ModelTurn:
        payload = {
            **self.config.extra_body,
            "model": self.config.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": self.config.extra_body.get("tool_choice", "auto"),
            "stream": False,
        }
        try:
            with self._session.post(
                self.config.endpoint, json=payload, headers=self.config.headers, timeout=timeout
            ) as response:
                response.raise_for_status()
                body = response.json()
            raw = body["choices"][0]["message"]
            message = {
                key: raw[key]
                for key in ("content", "tool_calls", "reasoning_content")
                if key in raw
            }
            message["role"] = "assistant"
        except requests.HTTPError as exc:
            raise AgentError(f"模型 {self.config.name} 请求失败（HTTP {exc.response.status_code}）") from None
        except requests.RequestException as exc:
            raise AgentError(f"模型 {self.config.name} 请求失败（{type(exc).__name__}）") from None
        except (KeyError, IndexError, TypeError, ValueError):
            raise AgentError(f"模型 {self.config.name} 响应格式无效") from None

        usage = body.get("usage") or {}
        details = usage.get("prompt_tokens_details") or {}
        return ModelTurn(message, {
            name: value
            for name, value in {
                "input_tokens": usage.get("prompt_tokens"),
                "output_tokens": usage.get("completion_tokens"),
                "cached_tokens": details.get("cached_tokens", usage.get("cached_tokens")),
                "cache_write_tokens": details.get("cache_creation_input_tokens"),
            }.items()
            if type(value) is int
        })
