#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""遥操作手线缆损耗缺口的**两条修法各自跑一遍完整判据** —— 选型前的最后一步。

> **为什么**：上一轮算出了"要进 25% 以内,μ 要 ≤0.11 或臂要 3 段"，
> 但那只是**一条判据**够了 —— 改了臂的段数会动**臂长/刚度/指尖力/助力** ⇒
> 别的判据可能因此不成立。⇒ 本脚本对每条修法**跑一遍 app 自己的完整预算与判据**
> （`tools/budget.py` 的 `evaluate`,不另立公式),把**全部判据**的结果并排摆出来
> ⇒ 决策者看到的是"改完之后这台的完整判据表",不是"一条判据够了"。

## 两条修法(由 `loss_sensitivity.py` 反解得到)
  A) **换线缆**:摩擦系数取目录里的设计值 `friction_coef_design`(0.10;PTFE 内衬线缆的量级)
     ⇒ 线缆损耗 23.0% ⇒ 过判据,且**几何不变**
  B) **改臂**:段数 5→3(每节包角不变)⇒ 绕行总包角 150°→90° ⇒ 损耗 24.6% ⇒ 过判据,
     但**臂的构型变了**(段数 ⇒ 臂长与刚度)

用法:
  python3 apps/telehand/tools/fix_options.py [--json <输出>]
"""
import argparse
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import budget as B          # ★ 用本 app 自己的预算与判据实现


PASS_CONCL = ("成立",)


def summarize(res):
    """evaluate 的结果 ⇒ [(判据 id, 成立?, 值, 阈值, 说明)]
    ★ 判据 id 取 `criterion_id`(本轮给 budget 的 judge() 补的)⇒ 与空间定义对齐。"""
    out = []
    for c in res.get("criteria") or []:
        concl = str(c.get("conclusion") or "")
        ok = True if concl.startswith("成立") else (False if concl else None)
        out.append((c.get("criterion_id") or "?", ok, c.get("value"), c.get("threshold"),
                    c.get("note") or "", concl))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()
    p = B.load_params()
    vid = "A-baseline"
    overlay = B.load_variant(vid)

    cases = []
    cases.append(("现状(基线)", copy.deepcopy(p), None))
    pA = copy.deepcopy(p)
    mu_design = float(pA["arm"]["cable"].get("friction_coef_design") or
                      pA["arm"]["cable"]["friction_coef"])
    pA["arm"]["cable"]["friction_coef"] = mu_design
    cases.append(("A 换线缆:μ %.2f(设计值;几何不变)" % mu_design, pA, None))
    pB = copy.deepcopy(p)
    n_old = int(pB["arm"]["segments"])
    pB["arm"]["segments"] = 3
    cases.append(("B 改臂:段数 %d→3(每节包角不变)" % n_old, pB, None))

    results = []
    print("== 遥操作手 · 线缆损耗的两条修法 × 完整判据 ==")
    for name, pp, _ in cases:
        res = B.evaluate(pp, vid, overlay)
        rows = summarize(res)
        n_bad = sum(1 for r in rows if r[1] is False)
        loss = None
        for cid, ok, val, thr, note, concl in rows:
            if cid == "cable_loss_ok":
                loss = val
        results.append({"case": name, "n_criteria": len(rows), "n_fail": n_bad,
                        "cable_loss_ok": loss,
                        "rows": [{"criterion_id": r[0], "ok": r[1], "value": r[2],
                                  "threshold": r[3], "note": r[4], "conclusion": r[5]}
                                 for r in rows]})
        print("  · %s ⇒ 判据 %d 条 · 不成立 %d 条%s"
              % (name, len(rows), n_bad,
                 (" · 线缆损耗 %.1f%%" % (loss * 100)) if isinstance(loss, (int, float)) else ""))
    # 并排表
    ids = []
    for r in results:
        for row in r["rows"]:
            if row["criterion_id"] not in ids:
                ids.append(row["criterion_id"])
    print()
    print("  | 判据 | " + " | ".join(r["case"].split(":")[0] for r in results) + " |")
    print("  |---|---|" + "|".join(["---"] * len(results)) + "|")
    for cid in ids:
        cells = []
        for r in results:
            hit = next((x for x in r["rows"] if x["criterion_id"] == cid), None)
            if hit is None:
                cells.append("—")
            else:
                cells.append("✓" if hit["ok"] else ("**✗**" if hit["ok"] is False else "?"))
        print("  | %s | %s |" % (cid, " | ".join(cells)))
    # 差异说明
    print()
    base = {x["criterion_id"]: x["ok"] for x in results[0]["rows"]}
    for r in results[1:]:
        cur = {x["criterion_id"]: x["ok"] for x in r["rows"]}
        changed = [k for k in cur if base.get(k) is not None and cur[k] != base[k]]
        broke = [k for k in changed if cur[k] is False]
        fixed = [k for k in changed if cur[k] is True]
        print("  · %s ⇒ 相对现状:变好 %s%s"
              % (r["case"], ("、".join(fixed) or "无"),
                 (" · **变差 %s**" % "、".join(broke)) if broke else ""))
    if args.json:
        os.makedirs(os.path.dirname(args.json), exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-fix-options/1.0", "app": "telehand",
                       "variant": vid, "results": results}, fh, ensure_ascii=False, indent=1)
        print("\n  已写:%s" % args.json)
    else:
        default_json = os.path.join(APP, "run", "out", "fix-options.json")
        os.makedirs(os.path.dirname(default_json), exist_ok=True)
        with open(default_json, "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-fix-options/1.0", "app": "telehand",
                       "variant": vid, "results": results}, fh, ensure_ascii=False, indent=1)
        print("\n  已写:%s" % os.path.relpath(default_json, APP))
    return 0


if __name__ == "__main__":
    sys.exit(main())
