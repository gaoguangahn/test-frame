"""动态模型 v3 上传。按设备提交最终用例和轮次，整批结束后冻结报告。"""
import configparser
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from urllib.parse import quote
from uuid import uuid4

import requests
from pydantic import AnyHttpUrl, TypeAdapter
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def load_server_url() -> str:
    """启动前读取报告服务地址，不发起网络请求。"""
    path = Path(__file__).with_name("server.ini")
    config = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8-sig") as source:
            config.read_file(source)
        url = TypeAdapter(AnyHttpUrl).validate_python(config.get("server", "url"))
    except (configparser.Error, ValueError) as error:
        raise ValueError(f"{path} 的 [server] url 必须是有效的 HTTP 或 HTTPS 服务根地址") from error
    return str(url).rstrip("/")


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat() if seconds is not None else None


def new_task(model, name, started_at, task_id=None, *, result_dir=None):
    if not model or not name:
        raise ValueError("报告任务需要设备型号和任务名")
    return dict(id=task_id or uuid4().hex, model_code=model, task_name=name,
                started_at=timestamp(started_at), result_dir=result_dir)


def _log_files(entries):
    """日志采集条目中的 name 是采集器名，path 的末段才是实际文件名。"""
    return [dict(name=PureWindowsPath(item["path"]).name, type=item["name"], stage=item["stage"], available=True)
            for item in entries]


def _capture_status(capture, enabled, case):
    """仅在 v3 请求中转换协议要求的采集状态。"""
    if not enabled:
        return "disabled"
    files = capture.get("logs") or capture.get("traces")
    if capture.get("errors"):
        return "partial" if files else "failed"
    if not files and case and (case.failure or {}).get("phase") == "setup":
        return "not_run"
    return "completed"


def _results(rows, kind):
    # 不修改 parsed_results.json 的原始对象或顺序，只移除上传副本的绝对路径。
    result = []
    for row in rows:
        data = dict(row)
        path = data.pop(kind + "_file", None)
        if path and not data.get(kind + "_name"):
            data[kind + "_name"] = PureWindowsPath(path).name
        result.append(data)
    return result


class ReportClient:
    def __init__(self, server_url: str, *, capture_enabled: bool = True):
        self.capture_enabled = capture_enabled
        self.base = None
        self.sent = set()
        self.url = server_url + "/api/v3"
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

    def register(self, task, info, *, testbed=None, analysis_enabled=True):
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
                          dict(serial=serial, version_code=env.get("system_version"), environment=env,
                               testbed=testbed, analysis_enabled=analysis_enabled))
        self.base = f"/devices/{device['id']}"

    def send(self, number, case, logs, traces, mark, state):
        """上传线程串行调用。收尾仅补传未确认的请求，避免重复发送大包。"""
        key = (number, case.case_id if case else "__round_logs__")
        if key in self.sent:
            return
        target = f"{self.base}/rounds/{number}"
        capture = state.get("capture", {})
        body: dict = dict(
            round=number, capture_status=_capture_status(capture, self.capture_enabled, case),
            analysis_status=state.get("analysis", {}).get("status", "not_run"),
            logs=_log_files(capture.get("logs", [])), log_result=_results(logs, "log"),
        )
        if case is None:
            self.put(target + "/logs", body)
        else:
            ext = case.extensions.get("dynamic_model", {})
            body.update(case_name=case.case_name, case_id=case.case_id, status=case.outcome,
                        failure=case.failure, started_at=timestamp(case.started_at),
                        finished_at=timestamp(case.stopped_at), action_stats=ext.get("action_stats"),
                        trace_result=_results(traces, "trace"),
                        traces=[dict(name=t["name"], scene=t.get("description") or "", available=True)
                                for t in capture.get("traces", [])])
            self.put(target + "/cases/" + quote(case.case_name, safe=""), body)
        mark(*key)
        self.sent.add(key)

    def finish_device(self, session, parsed, mark):
        if not self.base:
            raise RuntimeError("报告设备尚未注册")
        if parsed is not None and parsed.local_run_id != session.extensions["dynamic_model"]["local_run_id"]:
            raise ValueError("解析结果与会话不匹配")
        complete = session.exitstatus in (0, 1)
        rounds = {r.round: r for r in parsed.rounds} if parsed is not None else {}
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
                if parsed is not None and (not sample or ext.get("analysis", {}).get("status") in ("failed", "partial")):
                    complete = False
                if case.outcome == "pending":
                    raise ValueError("仍有用例未写入最终执行状态")
                self.send(r.round, case, sample.log_results if sample else [],
                          sample.trace_results if sample else [], mark, ext)
            if samples:
                raise ValueError("存在无法关联的解析用例")
            analysis = r.extensions.get("dynamic_model", {}).get("analysis", {})
            if parsed is not None and (not result or analysis.get("status") not in ("completed", "skipped")):
                complete = False
            state = r.extensions.get("dynamic_model", {})
            if parsed is None and not state.get("analysis"):
                state = dict(state, analysis={"status": "disabled"})
            self.send(r.round, None, result.round_logs if result else [], [], mark, state)
        if rounds:
            raise ValueError("存在无法关联的解析轮次")
        status = "completed" if complete else "partial"
        # 本地 Excel 按设备目录和解析落盘顺序读取，网络到达顺序可能不同。
        order = dict(testbed=session.testbed or "", rounds=[
            dict(round=r.round, cases=[case.case_name for case in r.cases]) for r in (parsed.rounds if parsed is not None else session.rounds)
        ])
        self.put(self.base + "/completion", dict(status=status, duration_seconds=session.duration, result_order=order,
                                           case_total=session.summary["total"], case_passed=session.summary["passed"]))
        return status
