"""供源码检查和 MCP 共用的静态 API 索引，不导入被分析的实现。"""

import ast
import inspect
from collections import defaultdict
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path


_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
# 这些能力的同名操作只展示驱动入口；时钟读取保留能力专属签名。
_DRIVER_CAPABILITIES = {
    "AppsCapability", "ScreenCapability", "DisplayCapability", "FilesCapability",
    "ClockCapability",
}


@dataclass(frozen=True)
class Entry:
    name: str
    signature: str
    doc: str
    path: Path
    line: int
    is_property: bool
    call_signature: inspect.Signature | None = None
    ancestors: tuple[str, ...] = ()
    forward_path: str | None = None


def _is_property(fn) -> bool:
    return any(isinstance(d, ast.Name) and d.id in {"property", "cached_property"} for d in fn.decorator_list)


def _bound_arguments(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.arguments:
    """移除绑定的 self/cls，保留其余 AST 参数及默认值的对应关系。"""
    args = deepcopy(fn.args)
    positional = args.posonlyargs + args.args
    if positional and positional[0].arg in ("cls", "self"):
        if len(args.defaults) == len(positional):
            args.defaults.pop(0)
        (args.posonlyargs if args.posonlyargs else args.args).pop(0)
    return args


def signature(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """沿用手册的签名格式，移除绑定的 self/cls，保留类型和默认值。"""
    args = _bound_arguments(fn)
    suffix = "" if _is_property(fn) else f"({ast.unparse(args)})"
    if fn.returns:
        suffix += " -> " + ast.unparse(fn.returns)
    return fn.name + suffix


def _call_signature(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> inspect.Signature | None:
    """构造可绑定调用参数的签名；默认值只记录是否存在，不执行源码表达式。"""
    if _is_property(fn):
        return None
    args = _bound_arguments(fn)
    parameters = []
    required_count = len(args.posonlyargs) + len(args.args) - len(args.defaults)
    for index, argument in enumerate(args.posonlyargs + args.args):
        kind = (inspect.Parameter.POSITIONAL_ONLY if index < len(args.posonlyargs)
                else inspect.Parameter.POSITIONAL_OR_KEYWORD)
        default = inspect.Parameter.empty if index < required_count else None
        parameters.append(inspect.Parameter(argument.arg, kind, default=default))
    if args.vararg:
        parameters.append(inspect.Parameter(args.vararg.arg, inspect.Parameter.VAR_POSITIONAL))
    for argument, value in zip(args.kwonlyargs, args.kw_defaults):
        default = inspect.Parameter.empty if value is None else None
        parameters.append(inspect.Parameter(argument.arg, inspect.Parameter.KEYWORD_ONLY, default=default))
    if args.kwarg:
        parameters.append(inspect.Parameter(args.kwarg.arg, inspect.Parameter.VAR_KEYWORD))
    return inspect.Signature(parameters)


def _class_name(expr) -> str | None:
    if isinstance(expr, ast.Subscript):
        return _class_name(expr.value)
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return expr.attr
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return expr.value
    return None


def _attributes(methods) -> dict[str, str]:
    """只识别构造器里的 self.x = Class(...) 或 self.x = 有类型注解的参数。"""
    constructor = methods.get("__init__")
    if constructor is None:
        return {}
    args = constructor.args
    annotations = {
        arg.arg: _class_name(arg.annotation)
        for arg in args.posonlyargs + args.args + args.kwonlyargs if arg.annotation
    }
    result = {}
    for statement in ast.walk(constructor):
        if not isinstance(statement, ast.Assign):
            continue
        value = statement.value
        name = (_class_name(value.func) if isinstance(value, ast.Call)
                else annotations.get(value.id) if isinstance(value, ast.Name) else None)
        if name:
            for target in statement.targets:
                if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                        and target.value.id == "self"):
                    result[target.attr] = name
    return result


def _public_binding(node: ast.ClassDef) -> str | None:
    """只读当前类自己声明的字符串常量，不执行源码，也不继承公开范围。"""
    binding = None
    for statement in node.body:
        if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
            continue
        targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
        if not any(isinstance(t, ast.Name) and t.id == "__case_api__" for t in targets):
            continue
        value = statement.value
        if (binding is not None or not isinstance(value, ast.Constant)
                or not isinstance(value.value, str) or not value.value.strip()):
            raise ValueError(f"{node.name}.__case_api__ 必须是唯一的非空字符串常量")
        binding = value.value
    return binding


def load_catalog(root: Path, bindings: Iterable[str], *, deduplicate: bool = True) -> tuple[dict[str, Entry], dict[str, str]]:
    """一次扫描公共 AW 声明和 GUIDE 绑定类，返回 API 条目与默认 AW 访问路径。"""
    source = Path(root).resolve() / "src" / "exfw"
    if not source.is_dir():
        raise FileNotFoundError(f"EXFW 源码目录不存在：{source}")
    classes = defaultdict(list)
    parents = {}
    common = {}
    for path in sorted(source.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                parents[node.name] = tuple(filter(None, (_class_name(base) for base in node.bases)))
                if path.is_relative_to(source / "aw"):
                    binding = _public_binding(node)
                    if binding is not None:
                        common[node.name] = binding
                methods = {
                    fn.name: fn for fn in node.body if isinstance(fn, _FUNCTIONS)
                    # setter/deleter 不覆盖属性 getter 的可读签名。
                    and not any(isinstance(d, ast.Attribute) and d.attr in {"setter", "deleter"}
                                for d in fn.decorator_list)
                }
                classes[node.name].append((path, methods, _attributes(methods)))
    public = set(bindings) | common.keys()
    for name in sorted(public):
        matches = classes[name]
        if not matches:
            raise ValueError(f"公开类不存在：{name}")
        if len(matches) > 1:
            locations = "、".join(str(record[0]) for record in matches)
            raise ValueError(f"公开类重名：{name}（{locations}）")
        if matches[0][0].is_relative_to(source / "aw") and name not in common:
            raise ValueError(f"AW 类未声明 __case_api__：{name}")

    def doc(owner, fn, seen=frozenset()):
        text = ast.get_docstring(fn) or ""
        key = (owner, fn.name)
        if text or key in seen:
            return text
        # 只沿单条直接转发查找文档，避免拿到实现中偶然调用的其他操作说明。
        if len(fn.body) != 1 or not isinstance(fn.body[0], (ast.Return, ast.Expr)):
            return ""
        value = fn.body[0].value
        if isinstance(value, ast.Await):
            value = value.value
        target = value.func if isinstance(value, ast.Call) else value
        chain = []
        while isinstance(target, ast.Attribute):
            chain.append(target.attr)
            target = target.value
        if not isinstance(target, ast.Name) or target.id != "self" or not chain:
            return ""
        destination = owner
        for attribute in reversed(chain[1:]):
            records = classes.get(destination, [])
            destination = records[0][2].get(attribute) if len(records) == 1 else None
            if destination is None:
                return ""
        records = classes.get(destination, [])
        original = records[0][1].get(chain[0]) if len(records) == 1 else None
        return doc(destination, original, seen | {key}) if original else ""

    declarations = {
        f"{owner}.{method}": (path, fn)
        for owner in sorted(public) for path, methods, _ in classes[owner]
        for method, fn in methods.items() if not method.startswith("_")
    }

    def ancestors(owner, seen=frozenset()):
        if owner in seen:
            return set()
        return {owner}.union(*(ancestors(base, seen | {owner}) for base in parents.get(owner, ())))

    entries = {}
    for name, (path, fn) in declarations.items():
        owner = name.split(".")[0]
        if (deduplicate and owner in _DRIVER_CAPABILITIES and f"AdbDriver.{fn.name}" in declarations
                and name != "ClockCapability.get_datetime"):
            continue
        # 只记录驱动明确的一跳转发；用于识别实际存在的能力路径，不公开内部能力类。
        forward_path = None
        body = [statement for statement in fn.body if not (
            isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)
            and isinstance(statement.value.value, str)
        )]
        if owner == "AdbDriver" and len(body) == 1 and isinstance(body[0], (ast.Return, ast.Expr)):
            value = body[0].value
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute):
                receiver = value.func.value
                if (isinstance(receiver, ast.Attribute) and isinstance(receiver.value, ast.Name)
                        and receiver.value.id == "self" and receiver.attr in classes[owner][0][2]):
                    forward_path = f"{receiver.attr}.{value.func.attr}"
        entries[name] = Entry(name, signature(fn), doc(owner, fn), path, fn.lineno,
                              _is_property(fn), _call_signature(fn), tuple(sorted(ancestors(owner))), forward_path)
    return entries, common
