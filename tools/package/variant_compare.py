#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""变体**并排对比** —— 候选之间的判据差异与**件清单差异**（拍板用）。

> **为什么**：选型材料里通常写的是"方案 A/B/F/J 哪个好"，
> 但采购/制造真正要问的是：**换了变体，件表会怎么变？**（多哪些件、少哪些件、动作时间差多少）
> ⇒ 本工具把两个问题合到一张表里：
>   ① 判据（从 app 的判据产物读）
>   ② 件清单（**按模型数字推导**的件 ∪ 关键词建议）**相对基准变体的增减**
> ⇒ 表是算出来的，不是人写的。

用法:
  python3 tools/package/variant_compare.py --app coffee-switch-actuator \
      --base A-belt-n20-slide --variants A-belt-n20-slide F-servo-rack-slide J-belt-stepper40t-slide
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--base")
    ap.add_argument("--variants", nargs="*", default=[])
    ap.add_argument("--out")
    args = ap.parse_args()
    sys.path.insert(0, os.path.join(ROOT, "tools", "package"))
    import select_variant as SV
    import derive_variant_parts as DVP

    vs = sorted(SV.variants(args.app))
    base = args.base or SV.baseline_variant(args.app)
    vids = args.variants or vs
    print("== 变体并排对比:%s(基准 %s)===" % (args.app, base))

    def parts_of(vid):
        ids = set()
        try:
            for r in DVP.derive(args.app, vid):
                ids.add(r["part_id"])
        except Exception as ex:
            print("  ! 推导失败(%s):%s" % (vid, ex))
        owned, sug = SV.usage_of(args.app, vid) if hasattr(SV, "usage_of") else ([], [])
        ids |= set(sug)
        return ids

    base_parts = parts_of(base)
    rows = []
    for vid in vids:
        rows_, src = SV.judge(args.app, vid)
        bad = [r[0] for r in rows_ if r[2] is False]
        act = None
        for r in rows_:
            if r[0] in ("action_time_ok", "action_time"):
                act = r[1]
        p = parts_of(vid)
        rows.append({"variant": vid, "n_criteria": len(rows_), "failing": bad,
                     "action_time": act, "parts": sorted(p),
                     "added": sorted(p - base_parts), "removed": sorted(base_parts - p),
                     "source": src})
    # 打印(新增/移除**按类分组** ⇒ "驱动板 15 选 1"这种噪声不淹没真件)
    def by_cat(ids):
        g = {}
        for pid in ids:
            try:
                c = DVP.classify(DVP.catalog_items(args.app).get(pid) or {})
            except Exception:
                c = "misc"
            g.setdefault(c, []).append(pid)
        out = []
        for c in sorted(g):
            lst = sorted(g[c])
            if len(lst) == 1:
                out.append(lst[0])
            else:
                out.append("%s(%d 选 1: %s…)" % (c, len(lst), "、".join(lst[:3])))
        return " · ".join(out) or "—"
    print()
    print("| 变体 | 判据 | 不成立 | 动作时间 | 件数 | 相对基准**新增** | 相对基准**移除** |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        at = ("%.2f s" % r["action_time"]) if isinstance(r["action_time"], (int, float)) else "—"
        print("| `%s`%s | %d 条 | %s | %s | %d | %s | %s |"
              % (r["variant"], " (基准)" if r["variant"] == base else "", r["n_criteria"],
                 ("、".join(r["failing"]) or "无"), at, len(r["parts"]),
                 by_cat(r["added"]), by_cat(r["removed"])))
    if args.out:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-variant-compare/1.0", "app": args.app,
                       "base": base, "rows": rows}, fh, ensure_ascii=False, indent=1)
        print("\n已写:%s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
