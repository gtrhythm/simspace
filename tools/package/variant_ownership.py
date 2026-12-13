#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""变体→件归属的**可确认版**：把"别的变体专属的件"剔掉 ⇒ 人工只需确认真正相关的件。

> **为什么**：归属表原口径是"这个变体要用哪些件"，人得**逐条枚举**（四台合计 367 件）。
> 但变体之间的件是**互斥**的：coffee 选 J 就**不选** A 的 N20 减速机族；telehand 选 A 就不选 B 的远端电机组。
> ⇒ 于是把件分成三类：
>   · **本变体涉及**（该变体的建议里出现）⇒ 必须确认
>   · **其它变体专属**（只出现在别的变体的建议里）⇒ **本变体不需要** ⇒ 直接排除
>   · **共享**（不出现在任何变体专属集合里，或被多个变体共同提到）⇒ 通常都要 ⇒ 待确认
> ⇒ 产出每个变体的「待确认清单」与「排除清单」⇒ **人工工作量按变体精确切分**。

用法:
  python3 tools/package/variant_ownership.py [--app <dir>] [--apply]
    --apply  把结果写进 catalog/variant_usage.json 的 part_ids(标 source=建议+共享)与 excluded
             （★ 仍是**机器建议**：写进 part_ids 只是"预填"，人工确认由 `selected_variant` 流程记录）
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def dump(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def catalog_ids(app):
    ids = set()
    d = os.path.join(ROOT, "apps", app, "catalog")
    for cf in sorted(os.listdir(d)):
        if not cf.startswith("parts") or not cf.endswith(".json"):
            continue
        doc = load(os.path.join(d, cf)) or {}
        for k in ("parts", "items"):
            v = doc.get(k)
            if isinstance(v, list):
                for it in v:
                    if isinstance(it, dict) and it.get("id"):
                        ids.add(str(it["id"]))
        for cat in doc.get("categories") or []:
            if isinstance(cat, dict):
                for it in (cat.get("items") or []):
                    if isinstance(it, dict) and it.get("id"):
                        ids.add(str(it["id"]))
    return ids


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 变体归属（可确认版：剔除别的变体专属件）==")
    for app in apps:
        up = os.path.join(ROOT, "apps", app, "catalog", "variant_usage.json")
        doc = load(up)
        if not doc:
            continue
        vs = doc.get("variants") or {}
        sug = {vid: set((v or {}).get("suggested") or []) for vid, v in vs.items()}
        all_ids = catalog_ids(app)
        # 某个件被**几个**变体提到 ⇒ 提到 ≥2 个 ⇒ 共享;只被 1 个提到 ⇒ 那个变体专属
        count = {}
        for vid, s in sug.items():
            for pid in s:
                count[pid] = count.get(pid, 0) + 1
        exclusive = {}
        for pid, n in count.items():
            if n == 1:
                owner = [vid for vid, s in sug.items() if pid in s][0]
                exclusive.setdefault(owner, set()).add(pid)
        print("  [%s] 目录 %d 件 · 变体 %d 个" % (app, len(all_ids), len(vs)))
        for vid in sorted(vs):
            own = sug.get(vid) or set()
            # ★ 排除的是**别的变体专属**的件(本变体不需要)——不是本变体自己的专属件
            all_exclusive = set()
            for o, s in exclusive.items():
                all_exclusive |= s
            excl = all_exclusive - own
            shared = set(all_ids) - excl - own
            todo = sorted(own | shared)
            print("      %-24s 待确认 %3d 件(本变体涉及 %d + 共享 %d) · 排除 %3d 件(别的变体专属)%s"
                  % (vid, len(todo), len(own), len(shared), len(excl),
                     (" ⇒ " + ", ".join(sorted(excl)[:3])) if excl else ""))
            vs[vid]["ownership_suggestion"] = {
                "involved": sorted(own),
                "shared": sorted(shared),
                "excluded_other_variants": sorted(excl),
                "to_confirm": todo,
                "basis": "本变体建议(%d) + 共享件(%d)；排除其它变体专属(%d)"
                         % (len(own), len(shared), len(excl)),
            }
        # ★ 人工工作量的**正确算法**:共享件**只需确认一次**(每个变体都一样),
        #   变体专属件各确认一次 ⇒ 总确认量 = 共享 + Σ专属
        all_exclusive = set()
        for o, ss in exclusive.items():
            all_exclusive |= ss
        shared_all = set(all_ids) - all_exclusive
        n_excl_total = sum(len(exclusive.get(v, set())) for v in vs)
        naive = len(vs) * len(all_ids)
        print("      ⇒ 人工确认量:**共享 %d 件(一次)+ 变体专属 %d 件次 = %d 件次**"
              "（朴素做法 %d 件次 ⇒ 降到 %.1f%%）"
              % (len(shared_all), n_excl_total, len(shared_all) + n_excl_total, naive,
                 100.0 * (len(shared_all) + n_excl_total) / max(naive, 1)))
        doc["ownership_summary"] = {
            "catalog_items": len(all_ids),
            "shared_confirm_once": len(shared_all),
            "exclusive_per_variant": {v: len(exclusive.get(v, set())) for v in vs},
            "total_confirm_rows": len(shared_all) + n_excl_total,
            "naive_rows": naive,
            "note": "共享件只确认一次;变体专属件各一次 ⇒ 人工确认量 = 共享 + Σ专属",
        }
        if args.apply:
            dump(up, doc)
            print("      已写入:%s 的 ownership_suggestion / ownership_summary" % os.path.relpath(up, ROOT))
    if not args.apply:
        print("  (未写;加 --apply 才落盘)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
