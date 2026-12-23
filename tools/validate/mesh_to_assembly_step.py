#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**对象清单 → 装配 STEP** —— 「唯一对象」派生**装配**的那一步。

★ **为什么需要(2026-12-23)**:用户诉求「**导出装配**」⇒ ⇒ 而装配必须是**从对象层长出来的**
  ⇒ ⇒ 纪律(ADR-0067 §6 风险条):**只用对象层**(`apps/<app>/catalog/objects.json`)
  ⇒ ⇒ **不许混用「成员包络」**——否则会重演「子件被施加两次变换」(ADR-0066 §1 层 3)。
  ⇒ ⇒ 装配层级 = **按 `member_id` 分组**(归属来自对象清单)⇒ ⇒ 这就是「装配」的正确定义:
  **一个成员 = 一组零件**。

★ **做法**:
  · 每个对象 ⇒ 规范网格 → 三角面 → 缝合成 **solid**(面片 B-rep)⇒ 摆到 `world_position_m`
  · 按 `member_id` 分组 ⇒ 每组一个 compound(⇒ 装配层级)
  · 顶层 compound ⇒ 写 STEP(FACETED_BREP)
  · 另出一份 `assembly-tree.json`(成员 → 零件 + 位置)⇒ 与 STEP 同源

★ **诚实边界**:
  · **FACETED**(面片)不是解析 B-rep ⇒ ⇒ 与「精确档」**不同源**(ADR-0066 §3.3 岔路仍在)
  · 缝合**不闭合**(实测三角面 +3.1% · 质心偏 ~10 mm)⇒ ⇒ 往返容差须显式规定
  · 颜色**不写进 STEP**(本工具只管几何)⇒ ⇒ 颜色在 `objects.json` 与渲染通道里

用法:
  python3 tools/validate/mesh_to_assembly_step.py --app coffee-switch-actuator \
      --out artifacts/<app>/assembly-from-objects.step
"""
import argparse
import json
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--tree", default=None)
    ap.add_argument("--no-solid", action="store_true", help="只做面片(不缝合)⇒ 快很多")
    args = ap.parse_args()

    ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
    MM = 1000.0
    from OCP.gp import gp_Pnt
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace,
                                    BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing,
                                    BRepBuilderAPI_Transform)
    from OCP.TopoDS import TopoDS_Compound, TopoDS_Shell, TopoDS
    from OCP.STEPControl import STEPControl_Writer, STEPControl_StepModelType
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SHELL

    objs_path = os.path.join(ROOT, "apps", args.app, "catalog", "objects.json")
    if not os.path.exists(objs_path):
        print("  [FAIL] 缺对象清单 ⇒ 先跑 tools/package/build_objects.py")
        return 1
    data = json.load(open(objs_path, encoding="utf-8"))
    objs = data.get("objects") or []
    base = os.path.join(ROOT, "apps", args.app)

    # ---- 按 member_id 分组(= 装配层级)----
    groups = {}
    for o in objs:
        groups.setdefault(o.get("member_id") or "(无归属)", []).append(o)

    builder = TopoDS_Compound()
    from OCP.BRep import BRep_Builder
    bb = BRep_Builder()
    bb.MakeCompound(builder)
    tree = {"schema": "simspace-assembly-tree/1.0", "app": args.app,
            "note": "★ 从对象清单生成(只用对象层)· 层级 = 按 member_id 分组",
            "members": []}
    n_solid = 0
    for mid in sorted(groups):
        mcomp = TopoDS_Compound()
        bb.MakeCompound(mcomp)
        entries = []
        for o in sorted(groups[mid], key=lambda x: x["object_id"]):
            mesh_abs = os.path.join(base, o["geometry"])
            if not os.path.exists(mesh_abs):
                continue
            mesh = json.load(open(mesh_abs, encoding="utf-8"))
            vs = mesh.get("vertices") or []
            ts = mesh.get("triangles") or []
            if not vs or not ts:
                continue
            px, py, pz = o["world_position_m"]
            sewing = BRepBuilderAPI_Sewing(1e-6, True, True, True, False)
            for t in ts:
                poly = BRepBuilderAPI_MakePolygon()
                for idx in t:
                    v = vs[idx]
                    poly.Add(gp_Pnt(v[0] * MM + px * MM, v[1] * MM + py * MM,
                                    v[2] * MM + pz * MM))
                poly.Close()
                sewing.Add(BRepBuilderAPI_MakeFace(poly.Wire(), True).Face())
            sewing.Perform()
            sewed = sewing.SewedShape()
            if args.no_solid:
                shape = sewed
            else:
                exp = TopExp_Explorer(sewed, TopAbs_SHELL)
                shells = []
                while exp.More():
                    shells.append(exp.Current())
                    exp.Next()
                if not shells:
                    shape = sewed
                else:
                    _mk = getattr(TopoDS, "Shell_s", None) or TopoDS.Shell
                    mk = BRepBuilderAPI_MakeSolid()
                    mk.Add(_mk(shells[0]))
                    shape = mk.Solid()
                    n_solid += 1
            bb.Add(mcomp, shape)
            entries.append({"object_id": o["object_id"], "world_position_m": o["world_position_m"],
                            "size_m": o["size_m"], "color": o.get("color"),
                            "geometry": o["geometry"]})
        bb.Add(builder, mcomp)
        tree["members"].append({"member_id": mid, "parts": entries, "part_count": len(entries)})
        print("  成员 %-12s ⇒ %2d 个零件" % (mid, len(entries)))

    out = args.out or os.path.join(ROOT, "artifacts", args.app, "assembly-from-objects.step")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    writer.Transfer(builder, STEPControl_StepModelType.STEPControl_AsIs)
    if writer.Write(out) != IFSelect_RetDone:
        print("  [FAIL] STEP 写不出去")
        return 1
    tree_path = args.tree or out.replace(".step", "-tree.json")
    with open(tree_path, "w", encoding="utf-8") as fh:
        json.dump(tree, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print("  ✓ 装配:成员 %d 个 · 零件 %d 个 · 缝合 solid %d 个"
          % (len(groups), len(objs), n_solid))
    print("  ⇒ %s (%.1f KB) + 装配树 %s"
          % (os.path.relpath(out, ROOT), os.path.getsize(out) / 1024,
             os.path.relpath(tree_path, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
