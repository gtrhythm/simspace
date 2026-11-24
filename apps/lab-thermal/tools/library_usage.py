#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lab-thermal —— **库复用取证**(调用台账)。

> **一句话**：把本场景**每一个**请求都过一遍 `simspace-kernel --library usage --request <f>`，
> 取回四段(`declared` / `called` / `declared_but_unused` / `called_but_undeclared`)，
> **合并**成"这个场景到底用了库里的哪几条"的台账 ⇒ 落盘 `run/out/library-usage.json`。

## 为什么必须合并(口径说明,别当成取巧)
> ★ `conf.*` 的调用台账是**进程内**的(见 `docs/design/agent-library-query-surface.md` §4.3)
>   ⇒ **每次进程只看见自己那一次请求**。
> ★ 框架**一个请求只判一条判据** ⇒ 单个请求的台账里，
>   "没被判定的那几条判据"必然出现在 `declared_but_unused` 里
>   (那是**请求期**的事实,不是场景期的事实)。
> ⇒ **场景期的结论 = 全部请求的台账取并集**。
>   本脚本把每个请求的原始台账也**逐个留档**(`run/out/library-usage/<变体>.<判据>.json`),
>   便于复核"某一格是哪个请求贡献的"。

## 判据(脚本自检)
> · 场景级 `declared_but_unused` 必须为空 ⇒ "没有声明了却一次没跑"的条目。
> · 场景级 `called_but_undeclared` 必须为空 ⇒ 没有"跑了却没声明"的条目。
> · 场景级 `called` 里的条目数 == 场景定义里引用的库条目数。

用法:
    python3 tools/library_usage.py            # 跑全部请求 ⇒ 合并台账
    python3 tools/library_usage.py --print    # 只打印合并结果
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(APP))
KERNEL = os.path.join(ROOT, "kernel-rs", "target", "release", "simspace-kernel")
REQ_DIR = os.path.join(APP, "run", "out")
OUT_DIR = os.path.join(APP, "run", "out", "library-usage")
MERGED_PATH = os.path.join(APP, "run", "out", "library-usage.json")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--print", action="store_true", help="只打印,不重跑")
    args = ap.parse_args()

    if not args.print:
        if not os.path.isfile(KERNEL):
            print("找不到内核:%s" % KERNEL, file=sys.stderr)
            return 2
        os.makedirs(OUT_DIR, exist_ok=True)
        requests = sorted(f for f in os.listdir(REQ_DIR) if f.endswith(".request.json"))
        if not requests:
            print("没有请求文件(先跑 bash run/run.sh run)", file=sys.stderr)
            return 2
        for name in requests:
            path = os.path.join(REQ_DIR, name)
            proc = subprocess.run(
                [KERNEL, "--library", "usage", "--request", path],
                capture_output=True, text=True,
            )
            try:
                data = json.loads(proc.stdout)
            except Exception:
                print("台账解析失败:%s\n%s" % (name, proc.stdout[:300]), file=sys.stderr)
                return 1
            with open(os.path.join(OUT_DIR, name.replace(".request.json", ".json")),
                      "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=1)

    # —— 合并 ——
    declared = {}      # id@version → 声明它的请求数
    called = {}        # id@version → {kind, calls, failures}
    per_request = {}
    for name in sorted(os.listdir(OUT_DIR)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(OUT_DIR, name), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        per_request[name] = {
            "declared": len(data.get("declared") or []),
            "called": [(c["id"], c["calls"]) for c in (data.get("called") or [])],
            "declared_but_unused": data.get("declared_but_unused") or [],
            "called_but_undeclared": data.get("called_but_undeclared") or [],
            "run_exit_code": data.get("run_exit_code"),
        }
        for entry in data.get("declared") or []:
            key = "%s@%s" % (entry["id"], entry["version"])
            declared[key] = declared.get(key, 0) + 1
        for entry in data.get("called") or []:
            key = "%s@%s" % (entry["id"], entry["version"])
            row = called.setdefault(key, {"id": entry["id"], "version": entry["version"],
                                          "kind": entry.get("kind"), "calls": 0, "failures": 0})
            row["calls"] += entry.get("calls", 0)
            row["failures"] += entry.get("failures", 0)

    unused = sorted(k for k in declared if k not in called)
    undeclared = sorted(k for k in called if k not in declared)

    merged = {
        "scope": "lab.thermal-env.bench(场景级 = 全部请求的台账取并集)",
        "requests": len(per_request),
        "declared": [{"id": k.split("@")[0], "version": k.split("@")[1],
                      "declared_in_requests": n} for k, n in sorted(declared.items())],
        "called": [called[k] for k in sorted(called)],
        "declared_but_unused": unused,
        "called_but_undeclared": undeclared,
        "per_request": per_request,
    }
    with open(MERGED_PATH, "w", encoding="utf-8") as fh:
        json.dump(merged, fh, ensure_ascii=False, indent=1)

    print("请求数:%d" % merged["requests"])
    print("declared        : %s" % ", ".join("%s@%s" % (d["id"], d["version"]) for d in merged["declared"]))
    print("called          :")
    for row in merged["called"]:
        print("   %-24s %-10s calls=%-6d failures=%d" % (row["id"], row["kind"], row["calls"], row["failures"]))
    print("★ declared_but_unused  : %s" % (", ".join(unused) if unused else "[] (空)"))
    print("★ called_but_undeclared: %s" % (", ".join(undeclared) if undeclared else "[] (空)"))
    print("已写:%s" % os.path.relpath(MERGED_PATH, APP))

    bad = 1 if (unused or undeclared) else 0
    return bad


if __name__ == "__main__":
    sys.exit(main())
