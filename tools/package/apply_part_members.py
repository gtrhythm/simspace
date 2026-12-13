#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把**已确认的件→成员归属**回填进制造包 ⇒ 并给出件级装配次序。

> **口径**：`apps/<app>/catalog/part_members.json` 里 `confirmed: true` 的行才生效
> （**机器建议不算确认** ⇒ 与紧固件签字同纪律）。
> 回填后：① `package.json` 的 `member_id` 更新 ② 生成**件级装配次序**（成员拓扑序 → 成员内件序）
> ⇒ 厂家按包造时就有"先装哪个件"的依据。

用法:
  python3 tools/package/apply_part_members.py [--app <dir>] [--dry-run]
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def dump(p, o):
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 件→成员 归属回填 ==")
    for app in apps:
        tab = load(os.path.join(ROOT, "apps", app, "catalog", "part_members.json"))
        if not tab:
            print("  [%s] 无归属表 ⇒ 跳过" % app)
            continue
        conf = {i["part_id"]: i for i in (tab.get("assignments") or [])
                if i.get("confirmed") and i.get("member_id")}
        pkg_p = os.path.join(ROOT, "apps", app, "manufacturing", "package.json")
        pkg = load(pkg_p)
        if not pkg:
            print("  [%s] 无制造包 ⇒ 跳过" % app)
            continue
        rows = pkg.get("rows") or []
        n_set = 0
        for r in rows:
            pid = str(r.get("part_id"))
            if pid in conf:
                if r.get("member_id") != conf[pid]["member_id"]:
                    r["member_id"] = conf[pid]["member_id"]
                    r["member_basis"] = "catalog/part_members.json 人工确认(confirmed:true · %s)" % conf[pid].get("decided_by", "")
                    n_set += 1
        # 件级装配次序:成员拓扑序(来自 order.json)→ 成员内按件名排序
        ordp = load(os.path.join(ROOT, "apps", app, "manufacturing", "assembly", "order.json")) or {}
        steps = ordp.get("steps") or []
        seq = []
        for st in steps:
            mem = st.get("member")
            mine = sorted([str(r.get("part_id")) for r in rows
                           if r.get("member_id") == mem and str(r.get("make_buy") or "").startswith("自制")])
            for m in mine:
                seq.append({"member": mem, "part_id": m,
                            "step": st.get("step"),
                            "fasteners": [c for c in (load(os.path.join(
                                ROOT, "apps", app, "manufacturing", "assembly", "fastener_bindings.json")) or {}).get("rows", [])
                                if c.get("parent") == mem or c.get("child") == mem]})
        out = {
            "schema": "simspace-part-assembly-order/1.0",
            "app": app,
            "note": ("件级装配次序：**成员拓扑序**(来自 assembly/order.json)→ 成员内按件名排序。"
                     "★ 成员顺序由装配层级决定；**同一成员内**的先后按件名排序"
                     "（**没有更细的依据** ⇒ 若有工艺先后要求请在 part_members.json 的 note 里写明)。"
                     "★ 只列**自制件**（外购件按到货与来料检验处理）。"),
            "member_confirmed_parts": len(conf),
            "parts_in_sequence": len(seq),
            "sequence": seq,
        }
        op = os.path.join(ROOT, "apps", app, "manufacturing", "assembly", "part_order.json")
        if not args.dry_run:
            dump(pkg_p, pkg)
            dump(op, out)
        print("  [%s] 确认 %d 件 · 回填 %d 件 · 件级次序 %d 条%s"
              % (app, len(conf), n_set, len(seq), "（dry-run）" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
