"""一次任务一个循环。模型提出工具调用，框架执行并追加真实结果。"""

import base64
import json
import logging
import math
import time
from typing import Protocol

from .contracts import AgentError, AgentResult, ModelTurn, Tool, ToolResult


logger = logging.getLogger(__name__)


class Model(Protocol):
    def complete(self, messages: list[dict], tools: list[dict], *, timeout: float) -> ModelTurn: ...


class AgentLoop:
    def __init__(self, model: Model, system_prompt: str, tools: list[Tool]):
        self.model = model
        self.system_prompt = system_prompt
        self.tools = {tool.name: tool for tool in tools}
        if len(self.tools) != len(tools) or "finish" in self.tools:
            raise ValueError("工具名称必须唯一，finish 由 Agent Loop 提供")

    def run(
        self,
        goal: str,
        initial: ToolResult,
        *,
        context: dict | None = None,
        finish_tool: Tool | None = None,
        max_turns: int = 16,
        timeout: float = 90,
    ) -> AgentResult:
        if type(max_turns) is not int or max_turns < 1 or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("max_turns 和 timeout 必须为正数")
        started = time.monotonic()
        deadline = started + timeout
        turns = []

        def result(status: str, summary: str) -> AgentResult:
            return AgentResult(status, summary, turns, time.monotonic() - started)

        def finish(status: str, summary: str) -> ToolResult:
            return ToolResult({"status": status, "reason": summary})

        tools = self.tools | {"finish": finish_tool or Tool(
            "finish", "确认最新观察已满足任务，或说明无法继续的原因。摘要写明页面证据。",
            {"status": {"type": "string", "enum": ["completed", "blocked"]},
             "summary": {"type": "string", "minLength": 1, "maxLength": 500}},
            finish,
        )}
        definitions = [tool.definition() for tool in tools.values()]
        task = f"任务：{goal}"
        if context:
            task += f"\n任务上下文：{_encode(context)}"
        messages = [
            {"role": "system", "content": self.system_prompt},
            _observation_message(f"{task}\n当前观察：{_encode(initial.data)}", initial.image),
        ]
        repeat = 0
        previous = None
        for step in range(1, max_turns + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return result("blocked", "AI 任务超时")
            record = {}
            turns.append(record)
            requested = time.monotonic()
            try:
                turn = self.model.complete(messages, definitions, timeout=remaining)
            except AgentError as exc:
                record.update(model_s=time.monotonic() - requested, error=str(exc))
                return result("blocked", str(exc))
            record.update(usage=turn.usage, model_s=time.monotonic() - requested)
            if logger.isEnabledFor(logging.DEBUG):
                content = turn.message.get("content")
                if isinstance(content, list):
                    content = "\n".join(part["text"] for part in content
                                        if isinstance(part, dict) and part.get("type") == "text"
                                        and isinstance(part.get("text"), str))
                if isinstance(content, str) and content.strip():
                    logger.debug("步骤 %d | 模型说明 | %s", step, content.strip())
            if time.monotonic() >= deadline:
                return result("blocked", "AI 任务超时")
            calls = turn.message.get("tool_calls") or []
            if not _can_answer(calls):
                # 没有可配对的调用 ID 时，追加纠正提示，设备不发生动作。
                record["error"] = "模型没有返回可配对的工具调用"
                logger.debug("步骤 %d | %s", step, record["error"])
                messages.append(_observation_message("请使用工具调用，每轮只返回一个工具。"))
                continue
            messages.append(turn.message)
            if len(calls) != 1:
                record["error"] = "模型一次请求了多个工具"
                for call in calls:
                    function = call.get("function")
                    name = function.get("name") if isinstance(function, dict) else None
                    logger.debug("步骤 %d | 未执行工具 %s | %s", step, name, record["error"])
                    _append_result(messages, call["id"], ToolResult({"ok": False, "reason": "本轮未执行；请每轮只调用一个工具"}))
                continue

            call = calls[0]
            try:
                function = call["function"]
                name = function["name"]
                record["tool"] = name
                if not isinstance(name, str) or name not in tools:
                    raise ValueError("工具未注册")
                arguments = json.loads(function["arguments"])
                if not isinstance(arguments, dict):
                    raise ValueError("工具参数必须为 JSON 对象")
                tools[name].validate(arguments)
            except (KeyError, TypeError, ValueError) as exc:
                output = ToolResult({"ok": False, "reason": f"工具参数无效：{exc}"})
                logger.debug("步骤 %d | 未执行工具 %s | %s", step, record.get("tool"), output.data["reason"])
            else:
                record["arguments"] = arguments
                if logger.isEnabledFor(logging.DEBUG):
                    log_args = arguments
                    if isinstance(arguments.get("text"), str):
                        log_args = arguments | {"text": f"<{len(arguments['text'])} 个字符>"}
                    logger.debug("步骤 %d | 调用工具 %s | %s", step, name, _encode(log_args))
                try:
                    output = tools[name].run(**arguments)
                except AgentError as exc:
                    record["error"] = str(exc)
                    return result("blocked", str(exc))

            record.update(result=output.data, image_bytes=len(output.image or b""))
            if time.monotonic() >= deadline:
                return result("blocked", "AI 任务超时")
            if record.get("tool") == "finish" and "status" in output.data:
                return result(output.data["status"], output.data["reason"])
            _append_result(messages, call["id"], output)

            # 同一工具不断得到同一失败结果时，提前退出，避免浪费调用。
            failure = (record.get("tool"), output.data.get("reason")) if output.data.get("ok") is False else None
            repeat = repeat + 1 if failure is not None and failure == previous else 0
            previous = failure
            if repeat >= 2:
                return result("blocked", f"工具重复失败：{failure[1]}")
        return result("blocked", f"AI 任务达到模型调用上限（{max_turns} 轮）")


def _encode(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _observation_message(text: str, image: bytes | None = None) -> dict:
    if image is None:
        return {"role": "user", "content": text}
    data_url = "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii")
    return {"role": "user", "content": [
        {"type": "text", "text": text},
        {"type": "image_url", "image_url": {"url": data_url}},
    ]}


def _append_result(messages: list[dict], call_id: str, output: ToolResult) -> None:
    messages.append({"role": "tool", "tool_call_id": call_id, "content": _encode(output.data)})
    if output.image is not None:
        # Chat Completions 的通用工具消息只承载文本，图片作为紧随其后的观察。
        messages.append(_observation_message("上一条工具结果对应的当前页面截图。", output.image))


def _can_answer(calls: object) -> bool:
    if not isinstance(calls, list) or not calls:
        return False
    ids = [call.get("id") for call in calls if isinstance(call, dict)]
    return len(ids) == len(calls) and all(isinstance(key, str) and key for key in ids) and len(set(ids)) == len(ids)

