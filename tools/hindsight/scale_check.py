#!/usr/bin/env python3
"""Synthetic native REST scale check; run with hindsight-pilot/.venv Python.

Creates one unique bank and leaves it for inspection. No deletes or retries.
Only 127.0.0.1:18888 is contacted; stdout is a reproducible JSON report.
This measures chunk retrieval, not LLM extraction or observation quality.
Use --bank exfw-scale-... --thresholds 0.4 0.5 for a read-only comparison.
"""
import argparse
import ast
import importlib.metadata
import json
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from uuid import uuid4

if not __debug__:
    raise SystemExit("Refusing Python -O: safety assertions must remain enabled.")

BASE = "http://127.0.0.1:18888"
PILOT = Path(sys.prefix).parent
READ_ONLY = False
SAFE = {"retain_extraction_mode": "chunks", "enable_observations": False,
        "enable_auto_consolidation": False, "enable_temporal_retrieval": False,
        "enable_graph_retrieval": False}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def emit(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def request(method, path, body=None, missing=False):
    assert path.startswith("/v1/default/banks/") or path in ("/health", "/openapi.json")
    assert not READ_ONLY or method == "GET" or (method == "POST" and path.endswith("/memories/recall")), "Read-only mode refuses writes"
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    start = time.perf_counter()
    try:
        with HTTP.open(req, timeout=180) as response:
            raw = response.read()
        return json.loads(raw), round((time.perf_counter() - start) * 1000, 1), len(raw)
    except urllib.error.HTTPError as exc:
        if missing and exc.code == 404:
            return None, 0, 0
        raise RuntimeError(f"{method} {path}: HTTP {exc.code}: {exc.read()[:500]!r}") from exc


def local_evidence():
    # Inspect code only; do not import the server or read its credential file.
    assert importlib.metadata.version("hindsight-api") == "1.4.1"
    tree = ast.parse((PILOT / "serve.py").read_text(encoding="utf-8"))
    values = {k.value: v.value for node in ast.walk(tree) if isinstance(node, ast.Dict)
              for k, v in zip(node.keys, node.values)
              if isinstance(k, ast.Constant) and isinstance(v, ast.Constant)}
    for key, expected in {"HINDSIGHT_API_EMBEDDINGS_PROVIDER": "onnx",
                          "HINDSIGHT_API_RERANKER_PROVIDER": "onnx", "HF_HUB_OFFLINE": "1"}.items():
        assert values.get(key) == expected, f"Local-only model evidence missing: {key}"
    for name in ("embed/model_quantized.onnx", "rank/model.onnx"):
        assert (PILOT / ".cache" / name).is_file()
    return {"package": "hindsight-api==1.4.1", "embedding": "local ONNX multilingual-e5-small",
            "reranker": "local ONNX hs-rerank-1", "extraction": "chunks bypasses LLM",
            "network_evidence": "fixed package version, offline launch evidence and resolved bank configuration; not a packet capture",
            "assumption": "18888 is the existing pilot serve.py instance"}


TARGETS = [
    ("target-search", "合成验收：百度搜索 magic9 后上下滑动三轮再返回首页。android.webkit.WebView 判断失败；改用搜索词和首页按钮判断。重启仍残留结果页，手动点首页后复验通过；自动恢复残留页尚未验证。"),
    ("target-clock", "合成验收：时钟中新建每天07:00闹钟，海浪铃声，振动开启。保存后检查列表时间、重复、铃声和振动，最后删除该测试闹钟并确认列表不再显示。"),
    ("target-conflict-old", "合成旧规则，已作废：星河手机相册删除截图后只检查缩略图消失，不检查最近删除。不要用于新用例。"),
    ("target-conflict-new", "合成现行规则：星河手机相册删除截图后必须检查最近删除中存在该图片；缩略图消失不足以证明完成。此规则取代只看缩略图的旧规则。"),
]
QUERIES = [
    ("search-zh", "百度搜索magic10上下滑动后返回首页，怎样判断页面并处理重启残留？哪些恢复已验证？", {"target-search"}),
    ("search-en", "In Baidu search, after scrolling results and restarting, how should the page be detected? Is automatic return to home verified?", {"target-search"}),
    ("clock-zh", "每天七点海浪铃声振动闹钟怎样保存检查并删除？", {"target-clock"}),
    ("conflict-zh", "星河手机相册删除截图后只看缩略图消失够吗？现在规则和旧规则有什么冲突？", {"target-conflict-new", "target-conflict-old"}),
    ("unrelated-zh", "如何配置企业数据库的跨区域自动故障切换？", set()),
    ("unrelated-en", "How do I deploy a Kubernetes ingress controller with mutual TLS?", set()),
]


def noise():
    apps = ["短信", "通讯录", "浏览器书签", "计算器", "文件管理", "录音机", "天气", "日历",
            "设置", "音乐", "视频", "地图", "应用商店", "邮件", "备忘录", "蓝牙", "热点", "钱包", "输入法", "屏幕亮度"]
    actions = ["打开列表", "切换排序", "添加收藏", "删除收藏", "修改显示", "检查空状态",
               "取消编辑", "进入详情", "返回上一页", "切换标签", "搜索条目", "清除搜索"]
    return [(f"noise-{i:03d}", f"合成手机业务记录{i:03d}：在{apps[i % 20]}中{actions[i // 20]}，使用虚构条目样本{i:03d}，检查页面提示、按钮可用和返回状态。本条只描述该模块，不构成其他模块规则。") for i in range(240)]


def verify(path):
    cfg, _, _ = request("GET", path + "/config")
    effective = cfg["config"]
    assert all(effective.get(k) == v for k, v in SAFE.items()), "Unsafe resolved bank config"
    # A decision-model reranker would introduce external calls; fail closed if configured.
    assert not effective.get("recall_decision_model_provider"), "Decision-model reranker configured"
    return {k: effective.get(k) for k in SAFE}


def retain(path, items):
    verify(path)
    payload = [{"document_id": name, "content": text, "metadata": {"synthetic": "true", "fixture": name}}
               for name, text in items]
    result, ms, _ = request("POST", path + "/memories", {"items": payload, "async": False})
    assert result.get("success") is True and not result.get("async"), result
    usage = result.get("usage", {})
    assert not any(usage.get(k, 0) for k in ("input_tokens", "output_tokens", "total_tokens")), usage
    emit({"phase": "retain", "documents": len(items), "ms": ms,
          "success": result["success"], "usage": usage})


def recall(path, phase, thresholds=(None, 0.5)):
    rows = []
    for threshold in thresholds:
        for name, query, expected in QUERIES:
            body = {"query": query, "budget": "low", "max_tokens": 160,
                    "types": ["world"], "include": {"entities": None}}
            if threshold is not None:
                body["min_scores"] = {"reranker": threshold}
            result, ms, size = request("POST", path + "/memories/recall", body)
            facts = result["results"]
            ids = [fact.get("document_id") or (fact.get("metadata") or {}).get("fixture") for fact in facts]
            hits = sum(doc in expected for doc in ids)
            row = {"phase": phase, "case": name, "reranker_floor": threshold, "ms": ms,
                   "response_bytes": size, "text_chars": sum(len(f["text"]) for f in facts),
                   "count": len(facts), "expected_documents": sorted(expected), "returned_documents": ids,
                   "relevant_count": hits, "precision": hits / len(ids) if ids else None,
                   "target_hit": bool(hits), "correct_abstention": not ids if not expected else None,
                   "results": facts}
            rows.append(row)
            emit(row)
    return rows


def main():
    global READ_ONLY
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--bank", help="Existing exfw-scale-* bank: recall only, never create or retain")
    target.add_argument("--low-width", type=int, help="New bank only: override fixed low retrieval width")
    parser.add_argument("--thresholds", type=float, nargs="+", default=[None, 0.4])
    args = parser.parse_args()
    assert all(x is None or 0 <= x <= 1 for x in args.thresholds)
    READ_ONLY = args.bank is not None
    if args.low_width is not None:
        if not 1 <= args.low_width <= 100:
            parser.error("--low-width must be in 1..100")
        SAFE.update(recall_budget_function="fixed", recall_budget_fixed_low=args.low_width)
    evidence = local_evidence()
    health, _, _ = request("GET", "/health")
    assert health.get("status") == "healthy" and health.get("database") == "connected"
    if READ_ONLY:
        assert re.fullmatch(r"exfw-scale-[A-Za-z0-9_-]+", args.bank), "Only synthetic scale banks allowed"
        path = "/v1/default/banks/" + args.bank
        emit({"phase": "read-only-preflight", "bank": args.bank, "evidence": evidence, "config": verify(path)})
        recall(path, "read-only-comparison", args.thresholds)
        return
    bank = "exfw-scale-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:10]
    path = "/v1/default/banks/" + bank
    existing, _, _ = request("GET", path + "/config", missing=True)
    assert existing is None, "Refusing existing bank"
    request("PUT", path, {"retain_extraction_mode": "chunks", "enable_observations": False})
    request("PATCH", path + "/config", {"updates": SAFE})
    emit({"phase": "preflight", "bank": bank, "evidence": evidence, "config": verify(path)})
    retain(path, TARGETS)
    before = recall(path, "baseline-4", args.thresholds)
    interference = noise()
    assert len(interference) >= 200 and len({x[1] for x in interference}) == len(interference)
    for offset in range(0, len(interference), 40):
        retain(path, interference[offset:offset + 40])
    after = recall(path, "expanded-244", args.thresholds)
    for old, new in zip(before, after):
        emit({"phase": "comparison", "case": new["case"], "reranker_floor": new["reranker_floor"],
              "target_hit_before_after": [old["target_hit"], new["target_hit"]],
              "precision_before_after": [old["precision"], new["precision"]],
              "count_before_after": [old["count"], new["count"]],
              "text_chars_before_after": [old["text_chars"], new["text_chars"]],
              "ms_before_after": [old["ms"], new["ms"]]})
    stats, _, _ = request("GET", path + "/stats?refresh=true")
    emit({"phase": "finished", "bank": bank, "config": verify(path), "stats": stats,
          "limitations": "Single run; exact fixture-document relevance, no semantic judge or client reranking. chunks-only cannot validate extracted/consolidated memory. Timing includes cold-cache effects."})


if __name__ == "__main__":
    main()
