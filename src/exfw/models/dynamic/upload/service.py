"""动态模型 v3 上传。按设备提交最终用例和轮次，整批结束后冻结报告。"""
from datetime import datetime, timezone
from urllib.parse import quote
from uuid import uuid4

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .. import server_config


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat() if seconds is not None else None


def new_task(model, name, started_at, task_id=None):
    if not model or not name:
        raise ValueError("报告任务需要设备型号和任务名")
    return dict(id=task_id or uuid4().hex, model_code=model, task_name=name, started_at=timestamp(started_at))


class ReportClient:
    def __init__(self):
        self.base = None
        self.sent = set()
        self.url = server_config.REPORT_SERVER_URL.rstrip("/") + "/api/v3"
        self.http = requests.Session()
        # 同一任务下 PUT 重试使用完全相同的正文，业务校验错误不重试。
        adapter = HTTPAdapter(max_retries=Retry(total=2, backoff_factor=0.3, allowed_methods={"PUT"},
                                               status_forcelist=(502, 503, 504)))
        for scheme in ("http://", "https://"):
            self.http.mount(scheme, adapter)

    def close(self):
        self.http.close()

    def put(self, path, payload):
        response = self.http.put(self.url + path, json=payload, timeout=(5, 30))
        if not response.ok:
            raise RuntimeError(f"报告上传 {path} HTTP {response.status_code} {response.text[:400]}")
        return response.json()

    def finish(self, task_id, status, end):
        return self.put(f"/tasks/{task_id}/completion", dict(status=status, finished_at=timestamp(end)))["report_id"]

    def register(self, task, info):
        if self.base:
            return

        env = dict(info["detail"])
        serial = info["serial"]
        model = info.get("model") or env.get("model")
        env["model"] = env.get("model") or model or ""
        if model and model != task["model_code"]:
            raise ValueError(f"{serial} 型号与报告任务不一致")
        path = f"/tasks/{task['id']}"
        self.put(path, task)
        device = self.put(path + "/devices/" + quote(serial, safe=""),
                          dict(serial=serial, version_code=env.get("system_version"), environment=env))
        self.base = f"/devices/{device['id']}"

    def send(self, number, case, logs, traces, mark):
        """上传线程串行调用。收尾仅补传未确认的请求，避免重复发送大包。"""
        key = (number, case.case_id if case else "__round_logs__")
        if key in self.sent:
            return
        target = f"{self.base}/rounds/{number}"
        if case is None:
            self.put(target + "/logs", dict(round=number, log_result=logs))
        else:
            ext = case.extensions.get("dynamic_model", {})
            body = dict(round=number, case_name=case.case_name, status=case.outcome,
                        started_at=timestamp(case.started_at), finished_at=timestamp(case.stopped_at),
                        action_stats=ext.get("action_stats"), trace_result=traces, log_result=logs)
            self.put(target + "/cases/" + quote(case.case_name, safe=""), body)
        mark(*key)
        self.sent.add(key)

    def finish_device(self, session, parsed, mark):
        if parsed.local_run_id != session.extensions["dynamic_model"]["local_run_id"]:
            raise ValueError("解析结果与会话不匹配")
        complete = session.exitstatus in (0, 1)
        rounds = {r.round: r for r in parsed.rounds}
        for r in session.rounds:
            result = rounds.pop(r.round, None)
            samples = {c.case_id: c for c in result.cases} if result else {}
            names = set()
            for case in r.cases:
                sample = samples.pop(case.case_id, None)
                if sample and sample.nodeid != case.nodeid:
                    raise ValueError("用例与解析结果不匹配")
                if case.case_name in names:
                    raise ValueError(f"第 {r.round} 轮存在重名用例 {case.case_name}")
                names.add(case.case_name)
                ext = case.extensions.get("dynamic_model", {})
                if not sample or case.outcome == "pending" or ext.get("analysis", {}).get("status") in ("failed", "partial"):
                    complete = False
                if case.outcome == "pending":
                    raise ValueError("仍有用例未写入最终执行状态")
                self.send(r.round, case, sample.log_results if sample else [],
                          sample.trace_results if sample else [], mark)
            if samples:
                raise ValueError("存在无法关联的解析用例")
            analysis = r.extensions.get("dynamic_model", {}).get("analysis", {})
            if not result or analysis.get("status") not in ("completed", "skipped"):
                complete = False
            self.send(r.round, None, result.round_logs if result else [], [], mark)
        if rounds:
            raise ValueError("存在无法关联的解析轮次")
        status = "completed" if complete else "partial"
        # 本地 Excel 按设备目录和解析落盘顺序读取，网络到达顺序可能不同。
        order = dict(testbed=session.testbed or "", rounds=[
            dict(round=r.round, cases=[case.case_name for case in r.cases]) for r in parsed.rounds
        ])
        self.put(self.base + "/completion", dict(status=status, duration_seconds=session.duration, result_order=order,
                                           case_total=session.summary["total"], case_passed=session.summary["passed"]))
        return status
