"""手动回放本项目的历史轮次。只缓存列表定位信息，不写提炼进度或正式记忆。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

from extract import LOCAL, ROOT, extract, load_config, messages, write_json
from transcript import SKILLS, digest, turns

INDEX = LOCAL / "replay-index.json"


def history():
    codex = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
    claude = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    for folder in ("sessions", "archived_sessions"):
        for path in (codex / folder).rglob("*.jsonl"):
            yield "codex", path
    for path in (claude / "projects").glob("*/*.jsonl"):
        yield "claude", path


def project_session(host, path):
    # 两端都以记录中的工作目录为准，避免按目录名猜测项目。
    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            row = json.loads(line)
            if host == "codex":
                if row.get("type") != "session_meta":
                    return None
                row = row["payload"]
            elif not row.get("cwd"):
                continue
            if Path(row.get("cwd") or "/").resolve() == ROOT:
                return row.get("id" if host == "codex" else "sessionId")
            return None


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()


def list_tasks(args):
    tasks = []
    skipped = 0
    for host, path in history():
        try:
            session = project_session(host, path)
            if not session:
                continue
            found = 0
            for turn, stamp, (skills, parts) in turns(host, path, session):
                if not skills and not args.all:
                    continue
                text = digest(parts)
                if not text:
                    continue
                ref = dict(host=host, path=str(path), session=session, turn=turn,
                           skills=sorted(skills), digest=fingerprint(text))
                title = " ".join(text.splitlines()[0].split())[:80]
                tasks.append((stamp or "", ref, title))
                found += 1
                if found >= args.limit:
                    break
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            skipped += 1
    tasks.sort(key=lambda t: t[0], reverse=True)
    tasks = tasks[:args.limit]
    LOCAL.mkdir(exist_ok=True)
    write_json(INDEX, [ref for _, ref, _ in tasks])
    for i, (stamp, ref, title) in enumerate(tasks, 1):
        label = "+".join(ref["skills"]) or "未识别"
        print(i, ref["host"], stamp, label, title)
    if not tasks:
        print("没有找到本项目的可回放轮次。旧记录可尝试 list --all。")
    if skipped:
        print(f"有 {skipped} 个记录文件未完整读取。", file=sys.stderr)


def replay(args):
    entries = json.loads(INDEX.read_text(encoding="utf8")) if INDEX.exists() else []
    if not 1 <= args.number <= len(entries):
        raise SystemExit("没有该序号，请先执行 list。")
    ref = entries[args.number - 1]
    host, path = ref["host"], Path(ref["path"])
    if project_session(host, path) != ref["session"]:
        raise SystemExit("会话来源已改变，请重新执行 list。")
    for turn, stamp, (skills, parts) in turns(host, path, ref["session"]):
        if turn != ref["turn"]:
            continue
        text = digest(parts)
        if fingerprint(text) != ref["digest"] or sorted(skills) != ref["skills"]:
            raise SystemExit("轮次内容已变化，请重新执行 list。")
        if not skills:
            if not args.skill:
                raise SystemExit("该轮没有 Skill 标记，请用 --skill 指定任务类型。")
            skills = {args.skill}
        elif args.skill and {args.skill} != skills:
            raise SystemExit("指定类型与已识别的 Skill 不一致。")
        print(host, stamp, "+".join(sorted(skills)), f"过滤后 {len(text)} 字符")
        if args.preview:
            for msg in messages(text, skills):
                print(f"\n[{msg['role']}]\n{msg['content']}")
            return
        config = load_config()
        if config is None:
            raise SystemExit("请先配置并启用 .ai-memory/memory.ini，或加 --preview 本地预览。")
        events = extract(config, text, skills)
        print(f"提炼成功，共 {len(events)} 条事件")
        print(json.dumps({"events": events}, ensure_ascii=False, indent=2))
        return
    raise SystemExit("原轮次已不可用，请重新执行 list。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    ls = commands.add_parser("list", help="列出当前仓库最近的任务轮次")
    ls.add_argument("--limit", type=int, default=20, help="最多显示多少轮，默认 20")
    ls.add_argument("--all", action="store_true", help="包括未识别 Skill 的轮次")
    ls.set_defaults(func=list_tasks)
    run = commands.add_parser("run", help="回放上次列表中的一轮，仅打印结果")
    run.add_argument("number", type=int)
    run.add_argument("--preview", action="store_true", help="只打印请求消息，不调用模型")
    run.add_argument("--skill", choices=sorted(SKILLS), help="为无标记的旧轮次指定类型")
    run.set_defaults(func=replay)
    args = parser.parse_args()
    if getattr(args, "limit", 1) < 1:
        parser.error("--limit 必须为正数")
    try:
        args.func(args)
    except Exception as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        parser.exit(1, f"回放失败，{type(exc).__name__}" + (f" HTTP {status}" if status else "") + "\n")


if __name__ == "__main__":
    main()
