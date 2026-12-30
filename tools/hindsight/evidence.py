"""Read bounded, explicitly referenced EXFW results into an allowlisted summary."""
from __future__ import annotations

import builtins
import json
import math
import os
from pathlib import Path
import re
import stat as stat_module
import time


_MAX_FILES = 4
_MAX_BYTES = 2 * 1024 * 1024
_PATH_START = r"(?:[A-Za-z]:[\\/]|/|(?:\.[\\/])?(?:outputs|artifacts)[\\/])"
_RESULT = re.compile(_PATH_START + r"[^\r\n`<>\"'\[\]()]*?session_result\.json\b")
_LINK = re.compile(r"\[[^\]\r\n]*\]\((?:<([^>\r\n]+)>|([^\r\n]+?))\)")
_QUOTED = re.compile(r"`([^`\r\n]+)`|\"([^\"\r\n]+)\"|'([^'\r\n]+)'|<([^>\r\n]+)>")
_PHASES = {"setup": "准备", "call": "执行", "teardown": "清理"}
_EXCEPTIONS = frozenset(
    name for name, value in vars(builtins).items()
    if isinstance(value, type) and issubclass(value, BaseException)
)
_OUTCOMES = ("passed", "failed", "skipped", "error", "pending")


def _candidates(text: str):
    """Extract paths only; never discover children or interpret commands."""
    seen = set()
    for line in text[-200_000:].splitlines():
        values = []
        debug = re.search(r"调试输出目录\s*[:：]?\s*(.+)", line)
        if debug:
            raw = debug.group(1).strip()
            link = _LINK.fullmatch(raw)
            if link:
                raw = link.group(1) or link.group(2)
            values.append((raw.strip("`\"'<> "), True))
        for match in _LINK.finditer(line):
            values.append((match.group(1) or match.group(2), False))
        for match in _QUOTED.finditer(line):
            values.append((next(value for value in match.groups() if value is not None), False))
        values.extend((match.group(0), False) for match in _RESULT.finditer(line))
        for value, directory in values:
            value = value.strip()
            if not directory and not value.endswith("session_result.json"):
                continue
            if value not in seen:
                seen.add(value)
                yield value, directory
                if len(seen) >= 32:
                    return


def _number(value) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _safe_path(value: str, root: Path, directory: bool) -> Path | None:
    # Backslashes are valid Windows separators, including in Markdown emitted on Unix.
    value = value.replace("\\", "/")
    if "\x00" in value or "://" in value or value.startswith("//"):
        return None
    path = Path(value)
    if not path.is_absolute():
        # Never reinterpret an absolute Windows drive path on a different platform.
        if re.match(r"^[A-Za-z]:", value):
            return None
        path = root / path
    if directory:
        path /= "session_result.json"
    try:
        relative = path.relative_to(root)
        if not relative.parts or relative.parts[0] not in ("outputs", "artifacts"):
            return None
        path = path.resolve(strict=True)
        relative = path.relative_to(root)
        if (len(relative.parts) < 2 or relative.parts[0] not in ("outputs", "artifacts")
                or path.name != "session_result.json"):
            return None
        return path
    except (OSError, RuntimeError, ValueError):
        return None


def _describe(data, path: Path, root: Path, since: float) -> str:
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int:
        return ""
    layout = data.get("artifact_layout")
    if (data["schema_version"], layout) not in ((2, "round"), (3, "case")):
        return ""
    started = data.get("started_at")
    if not _number(started) or started < since or started > time.time() + 1:
        return ""
    if not isinstance(data.get("config_path"), str):
        return ""
    output = data.get("output_dir")
    if not isinstance(output, str) or _safe_path(output, root, True) != path:
        return ""
    stopped, exitstatus = data.get("stopped_at"), data.get("exitstatus")
    if stopped is not None and (not _number(stopped) or stopped < started or stopped > time.time() + 1):
        return ""
    if exitstatus is not None and (type(exitstatus) is not int or exitstatus not in range(6)):
        return ""
    recorded = data.get("summary")
    if not isinstance(recorded, dict):
        return ""
    counts = dict.fromkeys(_OUTCOMES, 0)
    phases, kinds, numbers = set(), set(), set()
    if layout == "round":
        rounds = data.get("rounds")
        if not isinstance(rounds, list):
            return ""
        cases = []
        for item in rounds:
            if not isinstance(item, dict) or type(item.get("round")) is not int or item["round"] < 1:
                return ""
            if item["round"] in numbers or not isinstance(item.get("cases"), list):
                return ""
            numbers.add(item["round"])
            cases.extend(item["cases"])
    else:
        cases = data.get("cases")
        if not isinstance(cases, list) or "rounds" in data:
            return ""
    for case in cases:
        if not isinstance(case, dict) or case.get("outcome") not in _OUTCOMES:
            return ""
        if any(not isinstance(case.get(key), str) for key in ("case_id", "nodeid", "case_name")):
            return ""
        if layout == "case":
            for key in ("round", "repeat"):
                if key in case and (type(case[key]) is not int or case[key] < 1):
                    return ""
            if "round" in case:
                numbers.add(case["round"])
        counts[case["outcome"]] += 1
        failure = case.get("failure")
        if case["outcome"] not in ("failed", "error") or not isinstance(failure, dict):
            continue
        if failure.get("phase") in _PHASES:
            phases.add(_PHASES[failure["phase"]])
        kind = failure.get("type")
        if isinstance(kind, str) and kind in _EXCEPTIONS:
            kinds.add(kind)
    expected = {key: value for key, value in counts.items() if key != "pending"}
    expected["total"] = sum(expected.values())
    if any(type(recorded.get(key, 0)) is not int or recorded.get(key, 0) != value
           for key, value in expected.items()):
        return ""
    ended = stopped is not None and exitstatus is not None
    scope = f"轮次{len(numbers)}" if layout == "round" else f"执行{len(cases)}"
    if layout == "case" and numbers:
        scope += f"；轮次{len(numbers)}"
    result = (f"{scope}；通过{counts['passed']}，失败{counts['failed']}，"
              f"跳过{counts['skipped']}，错误{counts['error']}，待完成{counts['pending']}；"
              f"会话{'已结束' if ended else '未结束'}")
    if ended:
        result += "；退出状态：" + ("正常", "测试失败", "中断", "内部错误", "参数错误", "未收集用例")[exitstatus]
    if phases:
        result += "；失败阶段：" + "、".join(sorted(phases))
    if kinds:
        result += "；标准异常：" + "、".join(sorted(kinds)[:4])
    return result


def summary(text: str, root: Path, since: float) -> str:
    """Return only recent EXFW execution facts, never source text or identities.

    ``since`` is the UserPromptSubmit UNIX timestamp. Both the result file and
    its session start must be at least this recent. No directory is enumerated.
    """
    if not isinstance(text, str) or not _number(since) or since < 0:
        return ""
    try:
        root = root.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return ""
    descriptions, visited = [], set()
    for value, directory in _candidates(text):
        path = _safe_path(value, root, directory)
        if path is None or path in visited:
            continue
        visited.add(path)
        if len(visited) > _MAX_FILES:
            break
        try:
            metadata = path.stat()
            if (not stat_module.S_ISREG(metadata.st_mode) or metadata.st_mtime < since
                    or metadata.st_size > _MAX_BYTES):
                continue
            # Bound actual bytes read even if a file grows after stat().
            with path.open("rb") as stream:
                stat = os.fstat(stream.fileno())
                if (not stat_module.S_ISREG(stat.st_mode) or stat.st_mtime < since
                        or stat.st_size > _MAX_BYTES):
                    continue
                raw = stream.read(_MAX_BYTES + 1)
            if len(raw) > _MAX_BYTES:
                continue
            description = _describe(json.loads(raw), path, root, since)
            if description:
                descriptions.append(description)
        except (OSError, ValueError, TypeError, RecursionError):
            continue
    if not descriptions:
        return ""
    return "EXFW执行证据：" + "。".join(descriptions) + "。"
