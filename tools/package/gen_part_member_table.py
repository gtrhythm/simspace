#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**件→装配成员 归属表**（把"件级装配次序待排"变成"点一下确认"）。

> **为什么**：M5 的装配顺序目前是**成员级**的 ⇒ 制造包里那些**没有成员归属的自制件**
> 不知道"装到哪个成员上" ⇒ 厂家按包造时没有先后依据。
> ★ **诚实边界**：这些件的归属**在真源里没有声明**（catalog 的 `member_id` 为空、
>   visual-map 里没有同名项、BOM 挂接 linked=false）⇒ **机器不能猜**。
> ⇒ 本工具做的是：**把候选摆出来 + 给出规则可唯一确定的那些**（可自动填），
>   其余留成**逐件一行**的待确认项（人点一下）⇒ 比"295 件全靠人工排"小一个量级。

判定口径：
  ① **可自动定**：catalog 的 `group` + 名称里的手指位（thumb/index/…）与空间成员名**唯一匹配**
     ⇒ 写成 `suggestion`（**仍需人确认** ⇒ `confirmed: true` 才生效）
  ② **不可自动定**：给出候选成员列表 ⇒ 人从列表里选
  ③ **形状类**（catalog `group=dxf` ⇒ 是某个形状的板件，不是独立成员）⇒ 标"随形状走"

用法:
  python3 tools/package/gen_part_member_table.py [--app <dir>] [--apply]
"""
import os
import sys

# ★ 空间定义文件名**从清单读**(tools/apps.json 的 `space_file` 段)
#   ⇒ 工具里不再有逐 app 文件名表 ⇒ 新 app 入列不会 KeyError
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_registry import space_file_for
import argparse
import json
import re

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
FING = ("thumb", "index", "middle", "ring", "pinky")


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


def catalog_map(app):
    out = {}
    for cf in ("parts-made.json", "parts-standard.json", "parts-mechanics.json",
               "parts-motors.json", "parts-electronics.json", "parts-gauge.json", "parts.json"):
        p = os.path.join(ROOT, "apps", app, "catalog", cf)
        d = load(p)
        if not d:
            continue
        its = []
        for k in ("items", "parts"):
            if isinstance(d.get(k), list):
                its += [x for x in d[k] if isinstance(x, dict)]
        for c in (d.get("categories") or []):
            if isinstance(c, dict):
                its += [x for x in (c.get("items") or []) if isinstance(x, dict)]
        for it in its:
            if it.get("id"):
                out[str(it["id"])] = it
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 件→装配成员 归属表 ==")
    for app in apps:
        pkg_p = os.path.join(ROOT, "apps", app, "manufacturing", "package.json")
        pkg = load(pkg_p) or {}
        rows = pkg.get("rows") or []
        made = [r for r in rows if str(r.get("make_buy") or "").startswith("自制")]
        nomem = [r for r in made if not r.get("member_id")]
        if not nomem:
            print("  [%s] 自制件全部有成员归属 ⇒ 无待确认项" % app)
            continue
        _sp, _st = space_file_for(ROOT, app)
        sp = load(_sp) or {} if _sp else {}
        mem = [m.get("id") for m in sp.get("members", []) if m.get("id")]
        cat = catalog_map(app)
        vm = load(os.path.join(ROOT, "apps", app, "catalog", "visual-map.json")) or {}
        vmap = {str(p.get("part_id")): str(p.get("member_id")) for p in (vm.get("parts") or []) if p.get("part_id")}
        items = []
        n_auto = n_shape = 0
        for r in nomem:
            pid = str(r.get("part_id"))
            it = cat.get(pid, {})
            grp = str(it.get("group") or "")
            nm = str(it.get("name") or "")
            f = next((x for x in FING if x in nm.lower()), None)
            cand = []
            if pid in vmap:
                cand = [vmap[pid]]
            elif grp and grp != "dxf":
                cand = [m for m in mem if m.startswith(grp) and (f is None or m.endswith(f))]
            if pid in vmap:
                basis = "visual-map 同名项"
                kind = "auto"
            elif grp == "dxf":
                basis = "catalog group=dxf ⇒ 形状板件(随形状走,非独立成员)"
                kind = "shape"
                n_shape += 1
            elif len(cand) == 1:
                basis = "catalog group=%s + 名称手指位=%s ⇒ 唯一匹配空间成员" % (grp, f)
                kind = "auto"
                n_auto += 1
            elif cand:
                basis = "候选 %d 个 ⇒ 需人工选" % len(cand)
                kind = "choose"
            else:
                basis = "无候选 ⇒ 需人工指定"
                kind = "manual"
            items.append({
                "part_id": pid, "name": nm, "group": grp,
                "kind": kind, "basis": basis,
                "candidates": cand[:8],
                "suggested_member_id": (cand[0] if kind == "auto" else None),
                "member_id": None,          # ★ 人确认后填(confirmed:true 才生效)
                "confirmed": False,
                "decided_by": "", "note": "",
            })
        doc = {
            "schema": "simspace-part-member-table/1.0",
            "app": app,
            "note": ("件→装配成员 归属。★ **机器只给建议**：真源里这些件没有声明成员"
                     "（catalog member_id 空 · visual-map 无同名项 · BOM linked=false）"
                     "⇒ 人确认后把 `member_id` 填上并置 `confirmed: true` 才生效。"
                     "kind=shape 的行是形状板件（随形状走），通常标 `随所属形状` 即可。"),
            "counts": {"made_total": len(made), "without_member": len(nomem),
                       "auto_suggested": n_auto, "shape_like": n_shape,
                       "needs_choice": sum(1 for i in items if i["kind"] in ("choose", "manual"))},
            "assignments": items,
        }
        out_p = os.path.join(ROOT, "apps", app, "catalog", "part_members.json")
        if args.apply:
            dump(out_p, doc)
            print("  [%s] 已写 %s（可自动建议 %d · 形状类 %d · 待人工 %d）"
                  % (app, os.path.relpath(out_p, ROOT), n_auto, n_shape, doc["counts"]["needs_choice"]))
        else:
            print("  [%s] 自制 %d · 无成员 %d ⇒ 可自动建议 %d · 形状类 %d · 待人工 %d（加 --apply 落盘）"
                  % (app, len(made), len(nomem), n_auto, n_shape, doc["counts"]["needs_choice"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
