"""Codex / Claude Code 异步 Stop 入口。只写本机短期事件，不改团队知识。"""

import configparser
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

from transcript import clean, digest, read_turn

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCAL = ROOT / ".ai-memory"


def messages(text, skills):
    # 通用背景只发一次，同轮生成并调试时按业务顺序补充两段说明。
    sections = ["extract"] + [s for s in ("generate-case", "debug-case") if s in skills]
    prompt = "\n\n".join((HERE / "prompts" / f"{s}.md").read_text(encoding="utf8").strip()
                         for s in sections)
    return [{"role": "system", "content": prompt}, {"role": "user", "content": text}]


def extract(config, text, skills):
    import requests

    base = config["base_url"].rstrip("/")
    url = urlsplit(base)
    if (not url.hostname or url.username or url.password or url.query or url.fragment
            or not (url.scheme == "https" or url.scheme == "http"
                    and url.hostname in {"localhost", "127.0.0.1", "::1"})):
        raise ValueError("base_url")
    if not config["api_key"] or not config["model"]:
        raise ValueError("config")
    response = requests.post(
        base + "/chat/completions",
        headers={"Authorization": "Bearer " + config["api_key"]},
        json={"model": config["model"], "response_format": {"type": "json_object"},
              "messages": messages(text, skills)},
        timeout=(8, 75), allow_redirects=False,
    )
    response.raise_for_status()
    choice = response.json()["choices"][0]
    if choice.get("finish_reason") not in ("stop", None):
        raise ValueError("incomplete")
    events = json.loads(choice["message"]["content"])["events"]
    if not isinstance(events, list) or len(events) > 6:
        raise ValueError("events")
    result = []
    for event in events:
        fields = ("type", "context", "problem", "evidence", "resolution", "status")
        item = {key: clean(event[key].strip()) for key in fields}
        if (item["status"] not in {"observed", "unverified", "verified"}
                or any(not value for k, value in item.items() if k != "resolution")
                or sum(map(len, item.values())) > 1600):
            raise ValueError("event")
        result.append(item)
    return result


def write_json(path, data):
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def load_config():
    ini = configparser.ConfigParser(interpolation=None)
    ini.read(LOCAL / "memory.ini", encoding="utf-8-sig")
    return ini["memory"] if ini.getboolean("memory", "enabled", fallback=False) else None


def run(host, hook):
    config = load_config()
    if config is None:
        return
    if (hook.get("hook_event_name") != "Stop" or not hook.get("transcript_path")
            or Path(hook["cwd"]).resolve() != ROOT or hook.get("agent_id")):
        return
    turn = read_turn(host, hook)
    if not turn:
        return
    turn_id, timestamp, (skills, parts) = turn
    if not skills:
        return
    final = hook.get("last_assistant_message")
    if final and (not parts or parts[-1][1] != final):
        parts.append(("助手", final))
    text = digest(parts)
    if not text:
        return

    # 每轮独立占位，允许不同轮并行，Dreaming 清理事件后仍能识别重复回调。
    source = dict(host=host, session=hook["session_id"], turn=turn_id,
                  time=timestamp, skills=sorted(skills))
    key = hashlib.sha256(f"{host}:{source['session']}:{turn_id}".encode()).hexdigest()[:24]
    state = LOCAL / "state"
    state.mkdir(exist_ok=True)
    done, lock = state / (key + ".done"), state / (key + ".lock")
    pending = LOCAL / "pending" / (key + ".json")
    failed = state / (key + ".failed")
    if done.exists() or pending.exists():
        return
    try:
        if lock.exists() and time.time() - lock.stat().st_mtime > 300:
            lock.unlink(missing_ok=True)
        lock.touch(exist_ok=False)
    except FileExistsError:
        return
    try:
        if done.exists() or pending.exists():
            return
        events = extract(config, text, skills)
        if events:
            pending.parent.mkdir(exist_ok=True)
            write_json(pending, {"source": source, "events": events})
        done.touch()
        failed.unlink(missing_ok=True)
    except Exception as exc:
        # 不落盘请求、响应、密钥或原始对话。失败不标记为已处理。
        status = getattr(getattr(exc, "response", None), "status_code", None)
        write_json(failed, {"source": source, "error": type(exc).__name__, "http": status})
        raise
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        run(sys.argv[1], json.load(sys.stdin))
    except Exception as exc:
        print(json.dumps({"systemMessage": "EXFW memory extraction failed: " + type(exc).__name__}))
    else:
        print("{}")
