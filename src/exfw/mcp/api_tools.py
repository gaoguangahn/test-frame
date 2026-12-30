"""本机用例 API 查询。只分析框架源码，不连接手机或调用被查询的方法。"""

import re
from pathlib import Path
from typing import Literal

import yaml

from .api_catalog import Entry, load_catalog


ROOT = Path(__file__).resolve().parents[3]
ALIASES = {
    "熄屏": "灭屏", "息屏": "灭屏", "锁屏": "灭屏", "亮屏": "唤醒",
    "划动": "滑动", "截屏": "截图", "负一页": "负一屏", "点击": "单击",
    "环境光": "照度", "应用内滑动": "滑动应用", "负一屏滑动": "负一屏",
    "处理弹窗": "handle", "桌面搜索": "桌面下拉搜索",
}


def _models(root: Path) -> dict:
    models = {}
    for path in sorted((root / "src/exfw/models").glob("*/GUIDE.md")):
        with path.open(encoding="utf-8-sig") as guide:
            if guide.readline().strip() != "---":
                raise ValueError(f"{path} 缺少 YAML 文件头")
            header = []
            for line in guide:
                if line.rstrip() == "---":
                    break
                header.append(line)
            else:
                raise ValueError(f"{path} 的 YAML 文件头未闭合")
        spec = yaml.safe_load("".join(header))
        if not isinstance(spec, dict) or spec.get("name") != path.parent.name:
            raise ValueError(f"{path} 的 name 应与目录名一致")
        for field in ("description", "base_class", "aux_device"):
            if field == "aux_device" and field not in spec:
                continue
            if not isinstance(spec.get(field), str) or not spec[field].strip():
                raise ValueError(f"{path} 缺少 {field}")
        bindings = spec.get("bindings")
        if not isinstance(bindings, dict) or not all(
            isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip() for k, v in bindings.items()
        ):
            raise ValueError(f"{path} 的 bindings 应为字符串映射")
        if "prefer" in spec:
            raise ValueError(f"{path} 请用 replace 声明具体替代入口")
        replacements = spec.setdefault("replace", {})
        if not isinstance(replacements, dict) or not all(
            isinstance(key, str) and isinstance(targets, list) and targets
            and all(isinstance(target, str) for target in targets) and len(set(targets)) == len(targets)
            for key, targets in replacements.items()
        ):
            raise ValueError(f"{path} 的 replace 应将每个原入口映射到非空且不重复的入口列表")
        if spec["base_class"].split(".")[-1] not in spec["bindings"]:
            raise ValueError(f"{path} 缺少主基类绑定")
        spec["guide"] = path.relative_to(root).as_posix()
        models[spec["name"]] = spec
    return models


def list_models() -> list[dict]:
    """列出当前框架模型、基类、使用场景及规范路径。无需连接手机。"""
    return [
        {key: spec[key] for key in ("name", "base_class", "description", "guide")}
        for spec in _models(ROOT).values()
    ]


def _context(model: str | None, role: str = "main", *, deduplicate: bool = True):
    models = _models(ROOT)
    if model is not None and model not in models:
        raise ValueError(f"未知模型 {model}，可选 {', '.join(models)}")
    if role == "aux":
        device = models.get(model, {}).get("aux_device")
        if not device:
            raise ValueError("查询辅助机需要指定支持 aux_device 的模型")
        entries, common = load_catalog(ROOT, (), deduplicate=deduplicate)
        return entries, {k: v.replace("self.device", device) for k, v in common.items()}, {}
    if role != "main":
        raise ValueError("role 应为 main 或 aux")

    specs = [models[model]] if model else models.values()
    overrides = {k: v for spec in specs for k, v in spec["bindings"].items()}
    entries, common = load_catalog(ROOT, overrides, deduplicate=deduplicate)
    bindings = common | overrides if model else overrides | common
    if not model:
        return entries, bindings, {}

    # 同一绑定遵循源码继承关系：覆写后的入口使用子类签名，继承入口仍保留。
    groups = {}
    for entry in entries.values():
        owner, method = entry.name.split(".")
        groups.setdefault((bindings[owner], method), []).append(entry)
    for candidates in groups.values():
        for entry in candidates:
            owner = entry.name.split(".")[0]
            if any(owner in other.ancestors and other.name != entry.name for other in candidates):
                entries.pop(entry.name)

    # 同名设备包装自动覆盖，异名及一对多的场景由模型声明。
    replacements = models[model]["replace"].copy()
    for key in entries:
        owner, method = key.split(".")
        raw = f"AdbDriver.{method}"
        if owner not in common and bindings[owner] == "self.device" and raw in entries:
            replacements.setdefault(raw, [key])

    for source, targets in replacements.items():
        if source not in entries or source.split(".")[0] not in common:
            raise ValueError(f"{model} 的 replace 来源不是公共 API：{source}")
        for target in targets:
            if target not in entries or target in replacements:
                raise ValueError(f"{model} 的 replace 目标不存在或被再次替换：{source} -> {target}")

    # 旧入口只用来匹配查询，不能出现在当前模型的脚本候选中。
    redirects = {entries.pop(source): targets for source, targets in replacements.items()}
    return entries, bindings, redirects


def _prefix(entry: Entry, bindings: dict) -> str:
    owner = entry.name.split(".")[0]
    if entry.name in {"AdbDriver.connect", "UiElement.from_info"}:
        return owner
    return bindings[owner]


def _describe(entry: Entry, bindings: dict, *, detail: bool) -> dict:
    prefix = _prefix(entry, bindings)
    method = entry.signature if detail else entry.name.split(".")[1]
    result = {"name": entry.name, "call": f"{prefix}.{method}"}
    if detail:
        result["doc"] = entry.doc
        setup = {
            "page_waiter": f"PageWaiter({bindings['AdbDriver']})",
            "popup_handler": f"PopupHandler({bindings['AdbDriver']})",
            "tracer": "TraceCollector()", "perf": "SimpleperfCollector()", "detector": "PopupDetector()",
        }
        if prefix in setup:
            result["setup"] = f"{prefix} = {setup[prefix]}"
        imports = {
            "page_waiter": "from exfw.aw.verify import PageWaiter",
            "popup_handler": "from exfw.aw.popup import PopupHandler",
        }
        if prefix in imports:
            result["imports"] = [imports[prefix]]
        result["source"] = f"{entry.path.relative_to(ROOT).as_posix()}:{entry.line}"
    else:
        result["summary"] = entry.doc.partition("\n")[0][:90]
    return result


def _normalize(text: str) -> str:
    text = re.sub(r"等待\s*activity", "wait_activity", text, flags=re.IGNORECASE)
    for term, alias in ALIASES.items():
        text = text.replace(term, alias)
    return text.casefold()


def _names(entry: Entry, bindings: dict) -> tuple[str, ...]:
    method = entry.name.split(".")[1]
    prefix = _prefix(entry, bindings)
    names = entry.name, method, f"{prefix}.{method}"
    return names + ((f"{prefix}.{entry.forward_path}",) if entry.forward_path else ())


def _score(entry: Entry, bindings: dict, terms: list[str]) -> int:
    names = {name.casefold() for name in _names(entry, bindings)}
    method = entry.name.split(".")[1].casefold()
    doc = _normalize(entry.doc)
    title = doc.partition("\n")[0]
    score = 0
    for word in terms:
        if word in names:
            score += 20
        elif word in method or word in title:
            score += 8
        elif word in doc:
            score += 1
    return score


def search_api(query: str, model: str | None = None, limit: int = 5,
               role: Literal["main", "aux"] = "main") -> list[dict]:
    """按功能词或方法名查脚本 API。指定模型时返回实际入口，多种场景按摘要选择。辅助机传模型和 role=aux。"""
    terms = _normalize(query).split()
    if not terms or not 1 <= limit <= 12:
        raise ValueError("请输入查询词，limit 范围为 1 到 12")
    entries, bindings, redirects = _context(model, role)
    scores = {key: _score(entry, bindings, terms) for key, entry in entries.items()}
    # 精确查询被包装的方法时只返回实际候选。功能词查询保留场景自身的相关性。
    order = {}
    for source, targets in redirects.items():
        if len(terms) == 1 and terms[0] in {n.casefold() for n in _names(source, bindings)}:
            return [_describe(entries[key], bindings, detail=False) for key in targets[:limit]]
        score = _score(source, bindings, terms)
        if score:
            for index, target in enumerate(targets):
                scores[target] = max(scores[target], score)
                if len(targets) > 1:
                    order[target] = index

    ranked = sorted(
        (key for key in entries if scores[key]),
        key=lambda key: (-scores[key], order.get(key, len(entries)),
                         entries[key].path.is_relative_to(ROOT / "src/exfw/aw"), key),
    )
    return [_describe(entries[key], bindings, detail=False) for key in ranked[:limit]]


def get_api(names: str | list[str], model: str | None = None,
            role: Literal["main", "aux"] = "main") -> list[dict]:
    """查询 1 到 8 个脚本入口。遇到 alternatives 时按业务场景选择其中一个 name 再查询签名。"""
    requested = [names] if isinstance(names, str) else names
    if not 1 <= len(requested) <= 8:
        raise ValueError("请提供 1 到 8 个入口")
    entries, bindings, redirects = _context(model, role)
    result = []
    for name in dict.fromkeys(requested):
        targets = next((keys for old, keys in redirects.items() if name in _names(old, bindings)), None)
        if targets and len(targets) > 1:
            result.append({"name": name, "alternatives": [
                _describe(entries[key], bindings, detail=False) for key in targets
            ]})
            continue
        matches = targets or [key for key, entry in entries.items() if name in _names(entry, bindings)]
        if len(matches) == 1:
            result.append(_describe(entries[matches[0]], bindings, detail=True))
        else:
            result.append({"name": name, "error": "入口重名" if matches else "未找到入口", "matches": matches})
    return result
