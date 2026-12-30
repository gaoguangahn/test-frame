"""仅将获准的本轮 EXFW 事件投影为短文本，经验判断留给 Hindsight。"""
import json
import re


CREDENTIAL = re.compile(r"sk-[a-z0-9]|ghp_|AKIA[A-Z0-9]|bearer\s+\S|(?:密码|口令|密钥|password|api[_ -]?key|token)\s*[:：=]", re.I)
PRIVATE = re.compile(
    r"https?://|[/\\]|@|sk-|ghp_|AKIA|password|bearer|secret|token|api[_ -]?key|serial|cookie|credential"
    r"|密[钥码]|口令|凭据|手机号|账?号[:：]|账号|序列号|身份证|设备号|内网|ip地址|验证码|私钥|访问令牌"
    r"|\d{6}|[a-zA-Z0-9_-]{24,}|(?:\d{1,3}\.){3}\d{1,3}|(?:[a-f\d]{2}:){5}[a-f\d]{2}"
    r"|[a-zA-Z0-9]{10,}\d[a-zA-Z0-9]*|[{}<>=]|(?:self|device)\.|^\s*(?:from |import |def |class |Traceback|File |PS |SELECT |curl )", re.I,
)


def safe_parts(text):
    """丢弃代码、路径、凭据等所在片段。该过滤只面向已获准的测试材料。"""
    text = text[:200_000]
    text = re.sub(r"~~~.*?(?:~~~|$)|\x60{3}.*?(?:\x60{3}|$)", "", text, flags=re.S)
    text = re.sub(r"\x60[^\x60\n]+\x60|\[[^\]]*\]\([^)]*\)", "", text)
    parts = []
    for part in re.split(r"[\r\n。！？；]+", text):
        part = part.strip(" *#-")
        if len(part) >= 3 and not PRIVATE.search(part):
            parts.append(part)
    return parts


def bounded(text, limit):
    """超预算时保留场景和末尾的目标、纠正或验证范围。"""
    if len(text) <= limit:
        return text
    half = limit // 2
    return text[:half] + "…" + text[-(limit - half - 1):]


FIELDS = ("resourceId", "description", "text", "className", "textMatches", "descriptionMatches")
LOCATOR = re.compile(r"""\b(""" + "|".join(FIELDS) + r""")\s*=\s*r?(['"])([^'"\r\n]{1,96})\2""")
SIGNAL = re.compile(r"经验|纠正|误判|改用|改为|失败|修复|重试|超时|未找到|未命中|受阻|才能|不代表|容易|必须先")


def locator(attrs):
    """只接受原始定位字段。resourceId 中只放行 Android 的包名:id/名称形式。"""
    if not isinstance(attrs, dict):
        return ""
    fields = []
    for key in (*FIELDS, "keyword", "text_contains"):
        value = attrs.get(key)
        if not isinstance(value, str) or not 0 < len(value) <= 96 or not value.isprintable():
            continue
        check = re.sub(r"^([\w.]+:id)/([\w.]+)$", r"\1.\2", value) if key == "resourceId" else value
        if not PRIVATE.search(check) and not CREDENTIAL.search(check):
            fields.append(f"{key}={value}")
    return " ".join(fields)


def result_data(raw):
    if isinstance(raw, dict):
        if raw.get("structuredContent") or raw.get("structured_content"):
            return raw.get("structuredContent") or raw["structured_content"]
        raw = raw.get("content", raw)
    if isinstance(raw, list):
        raw = next((x.get("text") for x in raw if isinstance(x, dict) and x.get("type") == "text"), "")
    if isinstance(raw, str) and raw.lstrip().startswith("{"):
        try:
            return json.loads(raw)
        except ValueError:
            pass
    return raw


def lookup(event):
    """仅在查找失误时保留原条件和紧随的尝试，不收集常规点击。"""
    name = event["name"]
    raw = result_data(event.get("result"))
    data = raw if isinstance(raw, dict) else {}
    node = data.get("element") or {}
    if node.get("password") or any(n.get("password") for n in data.get("elements", [])):
        return "", False
    if name == "find_elements":
        target = locator(event["args"])
        if not target:
            return "", False
        if event["status"] == "failed":
            return f"查询失败 {target}", True
        if type(data.get("total")) is int:
            return f"查询 {target} 命中{data['total']}个", data["total"] == 0
    elif event["status"] == "failed":
        return f"{name} 调用失败", True
    elif (event["status"] == "success" and node and not node.get("editable")
          and not node.get("className", "").endswith("EditText")):
        if fields := locator(node):
            return f"{name} 调用成功 {fields}", False
    return "", False


def changed_locators(patch):
    """仅保留实际替换的定位条件，跳过新脚本及普通新增操作。"""
    changes = {"+": [], "-": []}
    for line in patch.splitlines():
        if line[:1] not in changes or CREDENTIAL.search(line) or not re.search(r"\.(?:\w*click|find\w*|wait_ui)\(", line):
            continue
        fields = locator({m[1]: m[3] for m in LOCATOR.finditer(line)})
        if fields:
            changes[line[0]].append(fields)
    if changes["-"] and changes["+"] and changes["-"] != changes["+"]:
        return "移除定位 " + "，".join(changes["-"]) + "，新增定位 " + "，".join(changes["+"])
    return ""


def summarize(events, reply):
    """只摘取排错证据。结果路径仅供本地 evidence 校验。"""
    lines, references = [], []
    missed = ""
    for event in events:
        kind = event["kind"]
        if kind == "assistant" and event["text"].strip() != reply.strip():
            if "历史经验，仅作参考" not in event["text"]:
                lines.extend(s for s in safe_parts(event["text"]) if SIGNAL.search(s))
        elif kind == "mcp":
            name = event["name"]
            if name == "find_elements" or (name in ("click", "double_click", "long_click")
                                           and (missed or event["status"] == "failed")):
                line, failed = lookup(event)
                # 单次查空也可能是在确认弹窗不存在，只有后续尝试才构成排错线索。
                if missed and line:
                    lines.extend((missed, line))
                missed = line if failed else ""
            elif name not in ("observe", "get_screenshot"):
                missed = ""
        elif kind == "edit":
            if change := changed_locators(event["patch"]):
                lines.append(change)
        elif kind == "command" and re.search(r"\b(?:pytest|case_preflight)\b", event["command"]):
            for line in event["output"].splitlines():
                if "调试输出目录" in line or "session_result.json" in line:
                    references.append(line)
                if (event.get("exit_code") and not CREDENTIAL.search(line)
                        and re.match(r"\s*(?:E\s+|>|FAILED |ERROR )", line)):
                    fields = locator({m[1]: m[3] for m in LOCATOR.finditer(line)})
                    error = re.search(r"\b[A-Za-z]{1,32}Error\b", line)
                    if fields or error:
                        lines.append(("异常 " + (error.group() if error else "") + " " + fields).strip())
    return bounded("\n".join(dict.fromkeys(lines)), 8192), "\n".join(references)[-120000:]
