"""每份 AdbLog 独立解析进程启动、清理事件及对应的 iAware 请求。"""

import re
from collections import defaultdict, deque
from collections.abc import Iterable
from operator import itemgetter

from ...base.base_analyser import BaseLogAnalyse
from .time_util import parse_log_time

KEYWORD_KILLING = "I ActivityManager: Killing"
KEYWORD_STARTUP = "I ActivityManager: Start proc"
KEYWORD_IAWARE_STARTUP = "I AwareLog: AppStart: req"

START_POLICY = {
    "S": "startService",
    "D": "bindService",
    "P": "provider拉起",
    "B": "三方应用广播",
    "b": "系统应用广播",
    "A": "启动Activity",
    "J": "jobSchedule",
    "Y": "账户同步",
    "R": "scheduleRestart",
    "M": "alarm",
    "MA": "alarm启动activity",
    "MB": "alarm广播",
    "MS": "alarm服务",
    "pA": "pending intent activity",
    "pB": "pending intent broadcast",
    "pS": "pending intent service",
}

START_POLICY_INDEX = {
    "U": "用户允许",
    "H": "系统应用拉起",
    "O": "同应用拉起",
    "E": "被拉起应用为系统应用",
    "F": "默认允许或禁止",
    "L": "白名单应用",
    "CL": "云推列表",
    "WP": "禁止WidgetProvider拉起其他应用",
    "ROP": "单次许可",
    "FBA": "省电精灵清理不再拉起",
    "SUB": "子账户控制",
    "SAS": "特殊允许",
    "GMS": "GMS拉起放行",
    "MS": "微软应用管家",
    "BLACK": "流氓应用",
    "WK": "近期杀死的桌面卡片",
}


def _kill_reason(reason: str) -> str:
    if "iAware" in reason:
        match = re.search(r"\[(.*?)\]", reason)
        text = match.group(1) if match else reason
        return "iAware " + re.sub(r"\(.*?\)", "", text).strip()
    return "empty" if "empty" in reason else reason.strip()


def _process_event(line: str, keyword: str) -> dict | None:
    fields = line.partition(keyword)[2].split(maxsplit=1)
    if not fields:
        return None
    _, _, process = fields[0].partition(":")
    name = process.partition("/")[0]
    if not name:
        return None
    if keyword == KEYWORD_KILLING:
        reason = _kill_reason(line.rpartition(":")[2])
    else:
        reason = line.partition("for ")[2].partition("{")[0].strip()
    return {"timestamp": parse_log_time(line[:18]), "process_name": name, "reason": reason}


def _iaware_request(line: str) -> dict | None:
    content = line.partition("I AwareLog: AppStart:")[2].strip()
    fields = [p.strip() for p in content.split(",") if not p.startswith("state:")]
    if len(fields) < 7 or ":" not in fields[2]:
        return None
    allowed = fields[1].rsplit(":", 1)[-1]
    if not allowed or allowed[0] not in "123456789":
        return None
    req = fields[0].rsplit(":", 1)[-1]
    policy = allowed[2:-1]
    return {
        "timestamp": parse_log_time(line[:18]),
        "target_name": fields[4],
        "request": START_POLICY.get(req, req),
        "policy": START_POLICY_INDEX.get(policy, policy),
        "caller": fields[6].partition(" ")[0],
        "cold": fields[2].split(":")[1][1:2] == "1",
    }


def parse_adb_events(lines: Iterable[str]) -> dict:
    """每次只处理一个文件。冷、热次数包含所有允许的请求，即使没有匹配到启动。"""
    kills, starts, requests = [], [], []
    for line in lines:
        if KEYWORD_KILLING in line:
            if event := _process_event(line.strip(), KEYWORD_KILLING):
                kills.append(event)
        elif KEYWORD_STARTUP in line:
            if event := _process_event(line.strip(), KEYWORD_STARTUP):
                starts.append(event)
        elif KEYWORD_IAWARE_STARTUP in line:
            if event := _iaware_request(line.strip()):
                requests.append(event)

    # 沿用原口径，每次启动消耗同进程中时间最早、严格早于启动的一条未用请求。
    pending = defaultdict(deque)
    timed = (req for req in requests if req["timestamp"] is not None)
    for req in sorted(timed, key=itemgetter("timestamp")):
        pending[req["target_name"]].append(req)
    for start in starts:
        queue = pending.get(start["process_name"])
        if queue and start["timestamp"] is not None and queue[0]["timestamp"] < start["timestamp"]:
            req = queue.popleft()
            start.update(request=req["request"], policy=req["policy"], caller=req["caller"])

    cold = sum(req["cold"] for req in requests)
    return {
        "kill_res": kills,
        "startup_res": starts,
        "cold_start_num": cold,
        "warm_start_num": len(requests) - cold,
    }


class AdbLogAnalyser(BaseLogAnalyse):
    def analyse(self, **kwargs):
        return self.success(parse_adb_events(self.context.iter_lines()))
