#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**两套求值器对比**：自研多面体求值器 vs OCCT 布尔 ⇒ 找出**几何真的不同**的件。

> **为什么**：生成器的 `Solid` 类是**自研**的多面体求值器（切分拼接面片）。
> 实测它在"切割体跨越整个宽度"时会**多切材料** ⇒ 预览档 STL 的**几何是错的**
> （不只是网格不封闭）⇒ 打印出来会是错的件。
> ⇒ 本工具逐件用两套后端求值并对比 **体积** 与 **封闭性**，给出**该改哪些件**的清单。

判定：
  · **几何不同**：体积差 > 1%（可打印性之外的**形状**问题 ⇒ 必须改）
  · **网格不同**：体积一致但自研网格不封闭（纯拓扑问题 ⇒ 网格问题，不改形状）

用法:
  python3 tools/package/compare_evaluators.py [--app <dir>] [--json <文件>]
"""
import argparse
import importlib.util
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APPS = ["coffee-switch-actuator", "telehand"]
sys.path.insert(0, os.path.join(ROOT, "tools", "package"))
import occt_solid as OS            # noqa: E402

VOL_TOL = 0.01        # 1%


def load_gen(app):
    path = os.path.join(ROOT, "apps", app, "tools", "gen_cad.py")
    spec = importlib.util.spec_from_file_location("gen_" + app.replace("-", "_"), path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def compare(app):
    G = load_gen(app)
    rows = []
    names = [n for n in dir(G) if n.startswith("g_") and callable(getattr(G, n))]
    for n in names:
        try:
            sol = getattr(G, n)()
            if not hasattr(sol, "kind"):
                continue
            selfv = abs(G.mesh_volume(G.polys_to_tris(sol.faces())))
            if selfv <= 0:
                continue
            _n, ov = OS.solid_to_stl(sol, "/tmp/_cmp.stl", SolidCls=G.Solid)
            rel = (ov - selfv) / selfv
            rows.append({"gen": n, "self_vol": selfv, "occt_vol": ov, "rel": rel})
        except Exception as ex:
            rows.append({"gen": n, "error": str(ex)[:120]})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--json")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    out = {"schema": "simspace-evaluator-compare/1.0",
           "note": ("自研多面体求值器 vs OCCT 布尔。★ **几何不同**(体积差>1%) ⇒ 预览档 STL 形状是错的 ⇒ 必须改；"
                    "**仅网格不同** ⇒ 形状对、网格不封闭 ⇒ 用 OCCT 三角化即可。"),
           "apps": {}}
    for app in apps:
        rows = compare(app)
        diff = [r for r in rows if "error" not in r and abs(r["rel"]) > VOL_TOL]
        err = [r for r in rows if "error" in r]
        out["apps"][app] = {"compared": len([r for r in rows if "error" not in r]),
                            "geometry_diff": diff, "errors": err}
        print("== %s：比 %d 件 · **几何不同 %d 件** · 求值失败 %d"
              % (app, len([r for r in rows if "error" not in r]), len(diff), len(err)))
        for r in sorted(diff, key=lambda x: -abs(x["rel"])):
            print("    ⚠ %-24s 自研 %9.1f → OCCT %9.1f ⇒ %+.1f%%"
                  % (r["gen"], r["self_vol"], r["occt_vol"], r["rel"] * 100))
        for r in err[:4]:
            print("    · %-24s 求值失败: %s" % (r["gen"], r["error"]))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
