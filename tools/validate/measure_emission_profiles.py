#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**发射档产物实测对比** —— 「每个算法/档的现状代码」= **产物长什么样**,不是函数名。

★ **为什么有它(2026-12-18)**:用户要「每个算法的说明文档」,并且明确说
  **「我要的现状代码,指的不是优化器发射器的代码、函数名,而是说,发射的代码结果」**
  ⇒ ⇒ 所以本文档的每一格都必须来自**实测产物**,而不是源码引用。

★ **实测四档**:
  ① **面片档** `artifacts/<app>/mesh/*.stl`        —— 三角网格(SDF+Surface Nets 求值)
  ② **平面档** `artifacts/<app>/assembly.step`      —— Rust 发射器:逐成员 PRODUCT 名 + 颜色
  ③ **装配树档** `artifacts/<app>/assembly-tree.step`—— 带 XCAF 装配层级的总装图
  ④ **精确档** `artifacts/<app>/assembly-exact.step`—— OCCT 解析 B-rep(真圆柱面/圆角面)

★ **测什么(每一档都测同样这七项,便于逐档对照)**:
  文件大小 · 实体(solid)数 · 面(face)数 · 三角面数(仅面片档) · 体积 ·
  成员命名覆盖(PRODUCT 名数) · 颜色覆盖(COLOUR_RGB 数) · 装配层级(NAUO 数)

用法: python3 tools/validate/measure_emission_profiles.py [--app telehand] [--json <报告>]
"""
import argparse
import json
import os
import re
import struct
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def stl_stats(path):
    """STL: 三角面数 + 散度定理体积(与 tools/package/mesh_props_export.py 同口径)。"""
    with open(path, "rb") as fh:
        head = fh.read(84)
        n = struct.unpack("<I", head[80:84])[0]
        data = fh.read()
    tris = []
    for i in range(n):
        off = i * 50
        vals = struct.unpack("<12fH", data[off:off + 50])
        tris.append((vals[3], vals[4], vals[5], vals[6], vals[7], vals[8],
                     vals[9], vals[10], vals[11]))
    vol = 0.0
    for t in tris:
        ax, ay, az, bx, by, bz, cx, cy, cz = t
        vol += (ax * (by * cz - bz * cy)
                - ay * (bx * cz - bz * cx)
                + az * (bx * cy - by * cx)) / 6.0
    return {"triangles": n, "volume": abs(vol)}


def step_text_stats(path):
    """STEP 文本层:PRODUCT 名数 / COLOUR_RGB 数 / NAUO 装配数。"""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    products = set(re.findall(r"PRODUCT\s*\(\s*'([^']*)'", text))
    named = {p for p in products if p and not re.fullmatch(r"[A-Z0-9_]+", p)}
    # 实际写法:COLOUR_RGB('',r,g,b) —— 裸逗号数值(不是括号包起来)
    colour_defs = re.findall(r"COLOUR_RGB\s*\(\s*'[^']*'\s*,\s*([-\d.eE+]+)\s*,\s*([-\d.eE+]+)\s*,\s*([-\d.eE+]+)\s*\)", text)
    colours = len({",".join(c) for c in colour_defs})
    nauo = len(re.findall(r"NEXT_ASSEMBLY_USAGE_OCCURRENCE", text))
    return {"product_names": len(named), "product_entities": len(products),
            "colour_rgb": colours, "nauo": nauo}


def step_occt_stats(path):
    """OCCT 读:实体数 / 面数 / 体积 / 几何有效性(与 validate_external.py 同一条路)。"""
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TopAbs import TopAbs_SOLID, TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.BRepCheck import BRepCheck_Analyzer

    reader = STEPControl_Reader()
    if reader.ReadFile(path) != IFSelect_RetDone:
        return {"error": "读取失败"}
    reader.TransferRoots()
    shape = reader.OneShape()

    def count(kind):
        exp = TopExp_Explorer(shape, kind)
        n = 0
        while exp.More():
            n += 1
            exp.Next()
        return n

    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    valid = BRepCheck_Analyzer(shape).IsValid()
    return {"solids": count(TopAbs_SOLID), "faces": count(TopAbs_FACE),
            "volume": abs(props.Mass()), "valid": bool(valid)}


def measure_app(app):
    art = os.path.join(ROOT, "artifacts", app)
    out = {"app": app}

    # ① 面片档
    mesh_dir = os.path.join(art, "mesh")
    if os.path.isdir(mesh_dir):
        files = sorted(f for f in os.listdir(mesh_dir) if f.endswith(".stl"))
        tot_vol = 0.0
        tot_tri = 0
        per = []
        for f in files:
            st = stl_stats(os.path.join(mesh_dir, f))
            tot_vol += st["volume"]
            tot_tri += st["triangles"]
            per.append({"part": f, "volume": st["volume"], "triangles": st["triangles"]})
        out["facet_profile"] = {"parts": len(files), "triangles": tot_tri,
                                "volume": tot_vol, "per_part": per}

    # ②③④ 三个 STEP 档
    for key, fname in [("flat_profile", "assembly.step"),
                       ("tree_profile", "assembly-tree.step"),
                       ("exact_profile", "assembly-exact.step")]:
        p = os.path.join(art, fname)
        if not os.path.exists(p):
            continue
        rec = {"bytes": os.path.getsize(p)}
        rec.update(step_text_stats(p))
        rec.update(step_occt_stats(p))
        out[key] = rec
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=None)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS

    print("== 发射档产物实测对比(产物现状,不是源码)==")
    results = []
    for app in apps:
        rec = measure_app(app)
        results.append(rec)
        print(f"\n--- {app}")
        fp = rec.get("facet_profile")
        if fp:
            print(f"  面片档  STL×{fp['parts']:3d}  三角面 {fp['triangles']:7d}  体积 {fp['volume']*1e6:12.3f} mm³")
        for key, label in [("flat_profile", "平面档  assembly.step"),
                           ("tree_profile", "树档    assembly-tree.step"),
                           ("exact_profile", "精确档  assembly-exact.step")]:
            r = rec.get(key)
            if not r:
                continue
            if r.get("error"):
                print(f"  {label}: {r['error']}")
                continue
            print(f"  {label}  {r['bytes']/1024:8.1f} KB  solid={r.get('solids',0):4d} face={r.get('faces',0):6d} "
                  f"体积={r.get('volume',0)*1e6:12.3f} mm³  名={r.get('product_names',0):3d} 色={r.get('colour_rgb',0):3d} "
                  f"装配={r.get('nauo',0):4d}")
        # 精确档**缺件**清单(覆盖缺口,不是精度问题)
        idx = os.path.join(ROOT, "artifacts", rec["app"], "csg-tree.json")
        ep = rec.get("exact_profile")
        if os.path.exists(idx) and ep and not ep.get("error"):
            try:
                tree = json.load(open(idx, encoding="utf-8"))
                mem = tree.get("members") or []
                with_geom = [m for m in mem
                             if int(m.get("solid_count") or 0) > 0
                             and str(m.get("geometry_source") or "") not in ("envelope",)]
                rec["exact_profile"]["csg_members_total"] = len(mem)
                rec["exact_profile"]["csg_members_with_geom"] = len(with_geom)
                rec["exact_profile"]["solid_gap"] = len(with_geom) - int(ep.get("solids", 0))
            except Exception as exc:  # 诚实:读不到就记原因
                rec["exact_profile"]["csg_read_error"] = str(exc)[:120]
        # 面片 vs 精确:总体积差
        fp = rec.get("facet_profile")
        ep = rec.get("exact_profile")
        if fp and ep and not ep.get("error") and fp["volume"] > 0:
            dv = (ep["volume"] - fp["volume"]) / fp["volume"] * 100.0
            print(f"  ⇒ 面片档 vs 精确档 总体积差 {dv:+.3f}%")
            gap = ep.get("solid_gap")
            if gap is not None:
                print(f"  ⇒ 精确档 solid {ep.get('solids')} vs csg-tree 有几何成员 {ep.get('csg_members_with_geom')}"
                      f" ⇒ 缺 {gap} 件(**覆盖缺口**,非精度问题)")
    if args.json:
        os.makedirs(os.path.dirname(args.json) or ".", exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-emission-profiles/1.0", "apps": results},
                      fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("\n报告:%s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
