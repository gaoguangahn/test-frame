"""检查源码 API 说明和模型绑定；不导入设备实现，也不连接设备。"""

import argparse
import ast
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from exfw.mcp.api_tools import _context, list_models
from exfw.mcp.api_catalog import load_catalog


def check(*, unbound: bool = False) -> None:
    entries, _, _ = _context(None)
    models = list_models()
    issues = [f"缺少源码说明：{name}" for name, entry in entries.items() if not entry.doc.strip()]
    if not entries:
        issues.append("没有公开 API 入口")
    if not models:
        issues.append("没有模型 GUIDE")
    for model in models:
        _context(model["name"])  # 同查询入口一起校验替代关系
    if issues:
        raise SystemExit("API 源码检查未通过\n" + "\n".join(sorted(issues)))
    aw_entries, common = load_catalog(ROOT, ())
    print(f"{len(entries)} 个公开入口，含 {len(common)} 个 AW 类的 {len(aw_entries)} 个入口。"
          f"{len(models)} 个模型的说明、绑定和替代关系检查通过。")
    if unbound:
        print("未公开且有公开方法的 AW 类（仅供人工核对，不自动发布）")
        for path in sorted((ROOT / "src/exfw/aw").rglob("*.py")):
            for cls in ast.parse(path.read_text(encoding="utf-8-sig")).body:
                if not isinstance(cls, ast.ClassDef) or cls.name.startswith("_") or cls.name in common:
                    continue
                if any(isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and not fn.name.startswith("_") for fn in cls.body):
                    print(f"  {path.relative_to(ROOT)}:{cls.lineno}  {cls.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unbound", action="store_true", help="额外列出未公开的 AW 类")
    check(unbound=parser.parse_args().unbound)
