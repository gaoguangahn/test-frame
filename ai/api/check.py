"""手册维护检查。仅在开发时运行，不导入设备框架。"""
import ast
from copy import deepcopy
from pathlib import Path

API = Path(__file__).resolve().parent
ROOT = API.parents[1]
# 用例公开入口。底层后端、pytest 插件和采集器实现不属于用例 API。
PUBLIC = set("""
AdbDriver AppsCapability HonorEnvironmentCapability SettingsCapability ScreenCapability
DisplayCapability FilesCapability ClockCapability
UiElement UiNode _Scope OcrResult OcrRecognizer TemplateMatchCapability
PopupDetector TraceCollector SimpleperfCollector CommonWaiter
DeviceCase DisplayLogs DisplayConfig DynamicCase DynamicReplayCase
DynamicTraceCollector DynamicLauncherMixin DynamicScenarioMixin DynamicDevice
ActionStatsRecorder PopupWaiter DynamicPopupHandler
""".split())


def methods():
    for path in (ROOT / "src/exfw").rglob("*.py"):
        for cls in ast.parse(path.read_text(encoding="utf-8-sig")).body:
            if not isinstance(cls, ast.ClassDef) or cls.name not in PUBLIC:
                continue
            for fn in cls.body:
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and not fn.name.startswith("_"):
                    yield f"{cls.name}.{fn.name}", (path, fn)


def signature(fn):
    args = deepcopy(fn.args)
    if args.args and args.args[0].arg in ("cls", "self"):
        args.args.pop(0)
    suffix = "" if any(ast.unparse(d) == "property" for d in fn.decorator_list) else f"({ast.unparse(args)})"
    if fn.returns:
        suffix += " -> " + ast.unparse(fn.returns)
    return fn.name + suffix


if __name__ == "__main__":
    docs = "\n".join(p.read_text(encoding="utf-8") for p in API.rglob("*.md"))
    entries = dict(methods())
    issues = sorted(PUBLIC - {name.split(".")[0] for name in entries})
    checked = 0
    for name, (path, fn) in entries.items():
        owner, method = name.split(".")
        if (owner in {"AppsCapability", "ScreenCapability", "DisplayCapability", "FilesCapability", "ClockCapability"}
                and "AdbDriver." + method in entries and name != "ClockCapability.get_datetime"):
            continue  # 同一操作只列驱动入口
        key = f"[{name}]("
        row = next((line for line in docs.splitlines() if key in line), "")
        checked += 1
        # 模型手册只写同名包装的差异，签名由 AW 维护。
        public = signature(fn) + "`" in row
        if owner in {"DynamicDevice", "DynamicLauncherMixin", "DynamicTraceCollector"}:
            base = "TraceCollector" if owner == "DynamicTraceCollector" else "AdbDriver"
            original = entries.get(f"{base}.{method}")
            if original:
                public = signature(fn) == signature(original[1]) and f".{method}`" in row
        if f"{path.name}#L{fn.lineno})" not in row or not public:
            issues.append(name)
    if issues:
        raise SystemExit("缺少入口或签名、位置有变化\n" + "\n".join(issues))
    print(f"{checked} 个公开入口、签名与源码行号一致")
