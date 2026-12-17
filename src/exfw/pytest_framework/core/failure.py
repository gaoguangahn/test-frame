"""从 pytest 异常中提取可上报的定位信息，详细异常链独立于终端展示。"""
from pathlib import Path
import re
import traceback


def compact(text: str, limit: int = 240) -> str:
    # 单行摘要用于进度事件，不把多行断言展开、终端控制字符传给 Runner。
    text = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", text).split())
    return text if len(text) <= limit else text[:limit-1] + "…"


def describe(item, call, report):
    info = call.excinfo
    crash = getattr(report.longrepr, "reprcrash", None)
    filename = getattr(crash, "path", None) or str(item.path)
    line = getattr(crash, "lineno", None)
    code = ""
    kind = "PytestFailure"
    message = getattr(crash, "message", None) or report.longreprtext or "pytest 阶段失败"
    if info is not None:
        kind = info.typename
        message = str(info.value).strip() or kind
        # 包装异常保留直接原因。不要把内部异常误判为已确认的业务根因。
        notes = getattr(info.value, "__notes__", ())
        if notes:
            message = f"{notes[-1]} | {message}"
        cause = info.value.__cause__
        if cause is not None and str(cause) not in message:
            cause_notes = getattr(cause, "__notes__", ())
            detail = f"{cause_notes[-1]} | {cause}" if cause_notes else str(cause)
            message += f" ← {type(cause).__name__}: {detail}"
        frames = traceback.extract_tb(info.value.__traceback__)
        if frames:
            # call 优先定位用例中的调用行。fixture 失败则定位到实际异常位置。
            frame = frames[-1]
            if report.when == "call":
                frame = next((f for f in reversed(frames) if Path(f.filename) == item.path), frame)
            filename, line, code = frame.filename, frame.lineno, frame.line or ""
    path = Path(filename)
    if path.is_relative_to(item.config.rootpath):
        path = path.relative_to(item.config.rootpath)
    return dict(phase=report.when, type=kind, message=compact(message),
                file=path.as_posix(), line=line, code=compact(code))


def summary(failure):
    if not failure:
        return ""
    where = failure["file"]
    if failure.get("line"):
        where += f":{failure['line']}"
    return f"[{failure['phase']}] {where} | {failure['type']}: {failure['message']}"


def attach_failure(item, call, report):
    """只保存字符串，不把异常对象和局部变量带进会话结果。"""
    if not report.failed:
        return
    try:
        report.exfw_failure = describe(item, call, report)
        if call.excinfo is not None:
            # 使用当前 pytest 节点的帧过滤策略，避免把 pytest/pluggy 调度栈作为业务调用链。
            tbfilter = getattr(item, "_traceback_filter", True)
            report.exfw_detail = str(call.excinfo.getrepr(style="long", chain=True, showlocals=False, tbfilter=tbfilter))
            report.exfw_short = (report.longreprtext if item.config.option.tbstyle == "short" else
                                  str(call.excinfo.getrepr(style="short", chain=True, showlocals=False,
                                                           tbfilter=tbfilter)))
    except Exception:
        # 第三方异常的 __str__ 或源码读取可能失败，不能遮蔽原始 pytest 结果。
        if not getattr(report, "exfw_failure", None):
            report.exfw_failure = dict(phase=report.when, type="PytestFailure",
                message=compact(report.longreprtext or "pytest 阶段失败"), file=item.nodeid.split("::")[0],
                line=None, code="")
