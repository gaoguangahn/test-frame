"""生成用例的离线预检。仅显式指定 --pytest 时在通过后启动 pytest。"""

import argparse
import ast
from functools import cache, partial
import subprocess
import sys
import tokenize

from . import api_tools


def _index(model, role, case_bases=()):
    # 搜索可合并同名能力，预检仍需要能力自己的实际签名。
    entries, bindings, redirects = api_tools._context(model, role, deduplicate=False)

    def path(entry):
        return api_tools._names(entry, bindings)[2]

    allowed = set(case_bases)
    for entry in entries.values():
        if entry.name.split(".")[0] in case_bases:
            allowed.update(entry.ancestors)
    available = [entry for entry in entries.values()
                 if bindings[entry.name.split(".")[0]] != "self"
                 or entry.name.split(".")[0] in allowed]
    active = {name: entry for entry in available
              for name in api_tools._names(entry, bindings)[2:]}
    unavailable = {path(entry) for entry in entries.values()} - active.keys()
    alternatives = {}
    for old, targets in redirects.items():
        for name in api_tools._names(old, bindings)[2:]:
            if name != path(old) or name not in active:
                alternatives[name] = [path(entries[key]) for key in targets]
                active.pop(name, None)

    # 角色表里的 main 是原始 AW 驱动，必须保留与模型包装入口的区别。
    spec = api_tools._models(api_tools.ROOT)[model]
    if role == "main" and (device := spec.get("aux_device")):
        raw_main = device.partition("[")[0] + '["main"]'
        for entry in [*entries.values(), *redirects]:
            if not entry.path.is_relative_to(api_tools.ROOT / "src/exfw/aw"):
                continue
            for name in api_tools._names(entry, bindings)[2:]:
                if not name.startswith("self.device."):
                    continue
                raw_name = raw_main + name.removeprefix("self.device")
                if entry in redirects:
                    alternatives[raw_name] = [path(entries[key]) for key in redirects[entry]]
                    active.pop(raw_name, None)
                elif raw_name not in alternatives:
                    active[raw_name] = entry
    return active, alternatives, bindings, unavailable


def _argument_error(call, entry):
    signature = entry.call_signature
    if signature is None:
        return "该入口是属性，请去掉调用括号"
    args = [None for arg in call.args if not isinstance(arg, ast.Starred)]
    kwargs = {kw.arg: None for kw in call.keywords if kw.arg is not None}
    # 展开项的内容未知，只检查显式提供的参数。
    unpacked = len(args) != len(call.args) or len(kwargs) != len(call.keywords)
    try:
        bind = signature.bind_partial if unpacked else signature.bind
        bind(*args, **kwargs)
    except TypeError as exc:
        return f"{exc}，请核对 {entry.name} 的签名"


class _Calls(ast.NodeVisitor):
    """只跟踪本方法内可识别的脚本绑定，不把任意同名局部变量当成框架对象。"""

    def __init__(self, index, spec, errors, helpers=()):
        self.index = index
        self.aux = spec.get("aux_device")
        self.device_table = self.aux.partition("[")[0] if self.aux else None
        # 用例属性与同名 pytest 参数提供同一角色表，统一到 GUIDE 的推荐路径。
        self.device_tables = ({self.device_table, self.device_table.removeprefix("self.")}
                              if self.device_table else set())
        self.errors = errors
        self.helpers = helpers
        self.aliases = {}
        self.active, self.alternatives, self.bindings, self.unavailable = index("main")
        # AW 子能力的同名方法可能只在驱动上展示。仅对注入对象和设备报告未知方法。
        self.receivers = {self.bindings.get("AdbDriver"), self.aux, *spec["bindings"].values()} - {"self"}
        if self.aux:
            self.receivers.add(self.aux.partition("[")[0] + '["main"]')

    def _receiver(self, expr):
        if isinstance(expr, ast.Name):
            if expr.id in self.aliases:
                return self.aliases[expr.id]
            if expr.id in self.device_tables:
                return self.device_table
            return expr.id if expr.id == "self" else None
        if isinstance(expr, ast.Attribute):
            parent = self._receiver(expr.value)
            if parent:
                return f"{parent}.{expr.attr}"
        if isinstance(expr, ast.Subscript) and self.aux:
            if (self._receiver(expr.value) == self.device_table
                    and isinstance(expr.slice, ast.Constant) and isinstance(expr.slice.value, str)):
                if expr.slice.value == "main":
                    return self.device_table + '["main"]'
                return self.aux
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
            return self.bindings.get(expr.func.id)
        return None

    def visit_Assign(self, node):
        self.generic_visit(node)
        receiver = self._receiver(node.value)
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.aliases[target.id] = receiver

    def visit_AnnAssign(self, node):
        self.generic_visit(node)
        if isinstance(node.target, ast.Name) and node.value:
            self.aliases[node.target.id] = self._receiver(node.value)

    def visit_Call(self, node):
        self.generic_visit(node)
        if not isinstance(node.func, ast.Attribute):
            return
        receiver = self._receiver(node.func.value)
        if not receiver:
            return
        if receiver == "self" and node.func.attr in self.helpers:
            return
        active, alternatives = self.active, self.alternatives
        if self.aux and receiver.startswith(self.aux):
            active, alternatives, _, _ = self.index("aux")
        name = f"{receiver}.{node.func.attr}"
        if name in active:
            reason = _argument_error(node, active[name])
        elif name in alternatives:
            reason = "当前模型请改用 " + "、".join(alternatives[name])
        elif name in self.unavailable:
            reason = "当前基类未提供该方法，请核对实际继承的用例基类"
        elif receiver in self.receivers:
            reason = "当前模型的脚本 API 未公开该方法，请用 search_api 核对"
        else:
            return
        if reason:
            self.errors.append(f"{node.lineno}:{node.col_offset + 1}: {name} — {reason}")


def check_source(source: str, *, model: str | None = None, nodeid: str = "") -> list[str]:
    """只编译和分析源码，不导入目标脚本。目录缓存的生命周期限于本次预检。"""
    try:
        tree = ast.parse(source)
        compile(tree, "<case>", "exec")
    except SyntaxError as exc:
        return [f"{exc.lineno}:{exc.offset}: {exc.msg}"]

    models = api_tools._models(api_tools.ROOT)
    if model and model not in models:
        return [f"未知模型 {model}，可选 {', '.join(models)}"]
    # 只有模型独占的 self 绑定可以独立推断模型；DeviceCase 等共享基类需明确模型。
    owners = {}
    for key, spec in models.items():
        for owner, binding in spec["bindings"].items():
            if binding == "self":
                owners.setdefault(owner, set()).add(key)
    bases = {owner: (next(iter(keys)) if len(keys) == 1 else None, (owner,))
             for owner, keys in owners.items()}
    _, _, selection = nodeid.partition("::")
    selectors = selection.partition("[")[0].split("::") if selection else []
    errors = []
    index = cache(_index)
    for cls in tree.body:
        if isinstance(cls, ast.ImportFrom):
            for item in cls.names:
                if item.asname and item.name in bases:
                    bases[item.asname] = bases[item.name]
        if not isinstance(cls, ast.ClassDef):
            continue
        known = [bases[name] for base in cls.bases
                 if (name := ast.unparse(base).split(".")[-1]) in bases]
        inferred = next((key for key, _ in known if key), None)
        case_bases = tuple(dict.fromkeys(owner for _, names in known for owner in names))
        if known:
            bases[cls.name] = inferred, case_bases
        if selectors and cls.name != selectors[0]:
            continue
        if inferred and model and inferred != model:
            errors.append(f"{cls.lineno}: {cls.name} 的模型是 {inferred}，与 --model {model} 不符")
            continue
        current = inferred or model
        if not current:
            if cls.name.startswith("Test"):
                errors.append(f"{cls.lineno}: 无法识别 {cls.name} 的基类，请指定 --model")
            continue
        case_bases = case_bases or (models[current]["base_class"].split(".")[-1],)
        lookup = partial(index, current, case_bases=case_bases)
        helpers = {method.name for method in cls.body
                   if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for method in cls.body:
            if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if len(selectors) > 1 and method.name.startswith("test_") and method.name != selectors[1]:
                continue
            _Calls(lookup, models[current], errors, helpers).visit(method)
    return errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="生成的 Python 文件或完整 pytest nodeid")
    parser.add_argument("--model", help="无法从基类推断时指定模型")
    parser.add_argument("--pytest", nargs=argparse.REMAINDER, help="通过后运行同一目标，后续参数透传给 pytest")
    args = parser.parse_args(argv)
    path = args.target.partition("::")[0]
    try:
        with tokenize.open(path) as stream:
            errors = check_source(stream.read(), model=args.model, nodeid=args.target)
    except (OSError, ValueError, SyntaxError) as exc:
        errors = [str(exc)]
    if errors:
        for error in errors:
            print(f"{path}:{error}", file=sys.stderr)
        return 2
    if args.pytest is None:
        print(f"脚本 API 预检通过 {args.target}")
        return 0
    return subprocess.call([sys.executable, "-m", "pytest", args.target, *args.pytest])


if __name__ == "__main__":
    sys.exit(main())
