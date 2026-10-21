#!/usr/bin/env python3
"""TC PoC 驱动:跑完五个样例,打印对照表。

用法:
    cd /data/wyc/for_docker/simspace/kernel
    python3 ../docs/research/verification/TC_POC_run.py
    # 或者(容器内):
    #   docker exec simspace python /opt/simspace/docs/research/verification/TC_POC_run.py
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "TC_POC_models")
sys.path.insert(0, HERE)

from TC_POC_runtime import run_model   # noqa: E402

CASES = [
    ("① 普通模型(认证子集内)", "simple_model.py", {}),
    ("② 程序生成 5 万实体", "big_model.py", {}),
    ("③ 程序新增类型 + 自定义观测量", "new_type_model.py", {}),
    ("④ 不终止的程序", "nonterm_model.py", {"fuel": 400_000, "deadline": 5.0}),
    ("⑤ 量纲错误(产物检查)", "dim_error_model.py", {}),
]


def main():
    print("=" * 96)
    print("TC PoC —— “模型 = 程序”基座的可跑原型")
    print("=" * 96)
    results = []
    for label, fname, budget in CASES:
        r = run_model(os.path.join(MODELS, fname), budget_kw=budget)
        results.append((label, r))
        print()
        print("-" * 96)
        print(f"{label}   ({fname})")
        print("-" * 96)
        print(f"  verification_regime : {r['verification_regime']}")
        rd = r["regime_detail"]
        print(f"    程序侧检查 : {rd['program']}"
              + ("" if rd["program"] == "certified"
                 else f"  ← {rd['program_reasons'][:2]}"))
        print(f"    产物侧检查 : {rd['spec']}"
              + ("" if rd["spec"] in ("certified", "n/a")
                 else f"  ← {rd['spec_reasons'][:2]}"))
        print(f"  规模         : {r['spec_stats']}")
        print(f"  程序 sha256  : {r['program']['sha256'][:16]}…")
        print(f"  产物 sha256  : {(r['provenance']['spec_sha256'] or '—')[:16]}…")
        print(f"  预算         : 用了 {r['budget']['fuel_used']} / {r['budget']['fuel_limit']} 燃料"
              f", 最大深度 {r['budget']['max_depth_seen']}")
        if r["fatal"]:
            print(f"  致命错误     : [{r['fatal']['code']}] {r['fatal']['message']}")
            print(f"  见证点       : {r['fatal'].get('witness')}")
        for c in r["certificates"]:
            line = f"  证书 {c['predicate']:<14s} {c['verdict']:<8s}"
            if c.get("value") is not None:
                line += f" value={c['value']:.6g} threshold={c['threshold']:.6g}"
            if c.get("reason"):
                line += f"\n      原因: {c['reason']}"
            print(line)
        for d in r["diagnostics"][:3]:
            print(f"  诊断 [{d.get('level')}:{d.get('code')}] {d.get('message')}")
            if d.get("reasons"):
                for rs in d["reasons"][:3]:
                    print(f"      - {rs}")
        for n in r["notes"][:3]:
            print(f"  备注: {n}")

    print()
    print("=" * 96)
    print("对照表")
    print("=" * 96)
    print(f"{'样例':<34s} {'制度':<11s} {'实体':>7s} {'类型':>5s} "
          f"{'行为':>5s} {'观测量':>6s}  结论")
    for label, r in results:
        s = r["spec_stats"]
        print(f"{label:<34s} {r['verification_regime']:<11s} {s['entities']:>7d} "
              f"{s['types']:>5d} {s['behaviors']:>5d} {s['observers']:>6d}  {r['summary']}")

    out = os.path.join(HERE, "TC_POC_results.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump([{"label": l, **r} for l, r in results], f,
                  ensure_ascii=False, indent=2, default=str)
    print(f"\n完整结果已写入 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
