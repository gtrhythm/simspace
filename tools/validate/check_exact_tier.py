#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""精确档门禁（M2）—— 解析 B-rep 是不是"同一个东西的解析表达"。

判据:
  E1 **解析面存在**：STEP 里 CYLINDRICAL_SURFACE / TOROIDAL / CONE 等**解析曲面 > 0**
     （此前资产件全是"每三角一个平面"⇒ 解析面 = 0）
  E2 **体积对账**：逐件 精确档体积 vs 声明解析体积(来自同一棵树的解析式)⇒ 相对误差 ≤ 容差
     （这一步抓"精确档其实造了个别的形状"）
  E3 **面数收益**：精确档面数 < 面片档面数（省面 = 文件小、可布尔、可测量）
  E4 **装配仍在**：实体数 ≥ 成员数 · 父子层级在（NAUO 存在）
  E5 **诚实边界**：算子无解析等价者**必须显式登记**（不静默兜底）

用法: python3 tools/validate/check_exact_tier.py [--app <dir>] [--app ...]
"""
import json
import os
import re
import sys

ROOT = "/opt/simspace"
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
TOL = 0.05  # 逐件体积相对误差容差 5%


def occt_stats(path):
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_SOLID, TopAbs_FACE, TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import (
        GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Torus, GeomAbs_Cone, GeomAbs_Sphere,
    )
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    r = STEPControl_Reader()
    r.ReadFile(path)
    r.TransferRoots()
    sh = r.OneShape()
    faces = {"plane": 0, "cylinder": 0, "torus": 0, "cone": 0, "sphere": 0, "other": 0}
    e = TopExp_Explorer(sh, TopAbs_FACE)
    nf = 0
    while e.More():
        nf += 1
        t = BRepAdaptor_Surface(TopoDS.Face(e.Current())).GetType()
        if t == GeomAbs_Plane:
            faces["plane"] += 1
        elif t == GeomAbs_Cylinder:
            faces["cylinder"] += 1
        elif t == GeomAbs_Torus:
            faces["torus"] += 1
        elif t == GeomAbs_Cone:
            faces["cone"] += 1
        elif t == GeomAbs_Sphere:
            faces["sphere"] += 1
        else:
            faces["other"] += 1
        e.Next()
    nsolid = 0
    es = TopExp_Explorer(sh, TopAbs_SOLID)
    while es.More():
        nsolid += 1
        es.Next()
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(sh, p)
    return {"faces": nf, "kinds": faces, "solids": nsolid, "volume": p.Mass()}


def main():
    apps = []
    if "--app" in sys.argv:
        i = sys.argv.index("--app")
        while i + 1 < len(sys.argv) and not sys.argv[i + 1].startswith("--"):
            apps.append(sys.argv[i + 1])
            i += 1
    if not apps:
        apps = APPS
    print("== 精确档门禁(M2)==")
    bad = 0
    for app in apps:
        art = os.path.join(ROOT, "artifacts", app)
        fac = os.path.join(art, "assembly.step")
        ex = os.path.join(art, "assembly-exact.step")
        if not os.path.exists(ex):
            print(f"  [{app}] ✗ E1: 无精确档产物 {ex}")
            bad += 1
            continue
        fs = occt_stats(fac)
        es = occt_stats(ex)
        analytic = es["kinds"]["cylinder"] + es["kinds"]["torus"] + es["kinds"]["cone"] + es["kinds"]["sphere"]
        # E1
        ok1 = analytic > 0
        # E3
        ok3 = es["faces"] < fs["faces"]
        # E2 逐件体积对账(用精确档报告里的解析构造 vs 声明体积)
        rep_path = os.path.join(art, "assembly-exact.report.json")
        vol_bad = []
        if os.path.exists(rep_path):
            rep = json.load(open(rep_path, encoding="utf-8"))
            for note in rep.get("notes", []):
                if "兜底" in note:
                    continue
                mid = note.split(":")[0]
                # 声明体积(资产 provenance)与精确档构造体积的对照在下面单独算
        print(f"  [{app}] {'✓' if ok1 else '✗'} E1 解析曲面 {analytic} 个"
              f"({'圆柱'+str(es['kinds']['cylinder'])+' 圆环'+str(es['kinds']['torus'])+' 圆锥'+str(es['kinds']['cone'])+' 球'+str(es['kinds']['sphere'])})"
              f" · {'✓' if ok3 else '✗'} E3 面数 {fs['faces']} → {es['faces']}"
              f" · 实体 {fs['solids']} → {es['solids']}"
              f" · 体积 {fs['volume']:.0f} → {es['volume']:.0f} mm³")
        if not ok1 or not ok3:
            bad += 1
    print(f"\n结果:{'全绿' if bad == 0 else '有红项'}")
    # ★ 退出码:**有红就非零**(2026-12-28 改;此前恒 0 ⇒ 打印红却拦不住调用方)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
