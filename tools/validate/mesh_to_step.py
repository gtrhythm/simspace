#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**规范网格 → STEP** —— 「唯一对象」派生 CAD 的那一步。

★ **为什么需要(2026-12-23)**:用户诉求「所有内容都从唯一对象导出」⇒ ⇒ 「件」的**规范几何基准**
  是 `simspace-mesh/1.0` ⇒ ⇒ CAD 必须**从它派生** ⇒ ⇒ 需要这条转换(与 `step_to_mesh.py` 对称)。

★ **口径(诚实登记)**:
  · 网格是**三角面片** ⇒ ⇒ STEP 里是 **FACETED_BREP**(每个三角面一个平面)⇒
    ⇒ **不是**解析 B-rep(真圆柱面/圆角面)—— 那是「精确档」的路子,且它走的是**第二个模型**(OCCT 从算子重建)
    ⇒ ⇒ **本文件产出的是「与渲染同源」的 CAD** ⇒ 而非「精确档」
  · 输出是 **compound of faces**(面片缝合成 solid 需要额外处理 ⇒ 暂不做 ⇒ **显式登记**)
  · 单位:规范网格是 **m** ⇒ STEP 惯例写 **mm** ⇒ 这里**导出时**换算(mm)并记录
  · 位置:网格是 **part-local** ⇒ ⇒ **世界位置由调用方施加**(与对象描述的 `world_position_m` 同口径)

用法:
  python3 tools/validate/mesh_to_step.py --mesh <path.mesh.json> --out <file.step> \
      [--place x y z] [--name <实体名>]
"""
import argparse
import json
import os
import sys


def dedup_vertices(vs, ts):
    """★ **顶点去重** ⇒ 相邻三角面**共享顶点/边** ⇒ OCCT sewing 才缝得上。

    ★ 根因(2026-12-23 实测):规范网格的三角形是「共享顶点索引」,但造面时若每个三角面
      **各自新建顶点** ⇒ ⇒ 面与面**不共享边** ⇒ ⇒ `BRepBuilderAPI_Sewing` 无从缝起
      ⇒ ⇒ **静默丢面**(laser 的 bench:7776 面 → 缝后 972 面)⇒ ⇒
      ⇒ ⇒ 正解 = **造面前按坐标去重**,让相邻面引用同一顶点。
    ⇒ 返回 (去重后的顶点表, 重映射后的三角面索引)
    """
    key_of = {}
    uniq = []
    remap = []
    for v in vs:
        k = (round(float(v[0]), 9), round(float(v[1]), 9), round(float(v[2]), 9))
        if k not in key_of:
            key_of[k] = len(uniq)
            uniq.append(v)
        remap.append(key_of[k])
    return uniq, [[remap[i] for i in t] for t in ts]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesh", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--place", nargs=3, type=float, default=[0.0, 0.0, 0.0],
                    help="世界位置(m)· 与对象描述 world_position_m 同口径")
    ap.add_argument("--name", default="")
    args = ap.parse_args()

    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace,
                                    BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing)
    from OCP.TopoDS import TopoDS_Compound, TopoDS_Shell
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.STEPControl import STEPControl_Writer, STEPControl_StepModelType
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.Interface import Interface_Static

    with open(args.mesh, encoding="utf-8") as fh:
        mesh = json.load(fh)
    if mesh.get("format") != "simspace-mesh/1.0":
        print("  [FAIL] 规范格式应为 simspace-mesh/1.0,实际 %r" % mesh.get("format"))
        return 1
    vs = mesh.get("vertices") or []
    ts = mesh.get("triangles") or []
    if not vs or not ts:
        print("  [FAIL] 网格为空")
        return 1

    MM = 1000.0
    px, py, pz = args.place
    # ★ 顶点去重 ⇒ 相邻面共享边 ⇒ sewing 才缝得上(否则静默丢面)
    uvs, uts = dedup_vertices(vs, ts)
    sewing = BRepBuilderAPI_Sewing(1e-6, True, True, True, False)
    n_face = 0
    for t in uts:
        poly = BRepBuilderAPI_MakePolygon()
        for idx in t:
            v = uvs[idx]
            poly.Add(gp_Pnt(v[0] * MM + px * MM, v[1] * MM + py * MM, v[2] * MM + pz * MM))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
        sewing.Add(face)
        n_face += 1
    sewing.Perform()
    sewed = sewing.SewedShape()
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SHELL
    shells = []
    exp = TopExp_Explorer(sewed, TopAbs_SHELL)
    while exp.More():
        shells.append(exp.Current())
        exp.Next()
    if not shells:
        print("  [FAIL] 面片缝合后没有壳")
        return 1
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
    from OCP.TopoDS import TopoDS
    # ★ MakeSolid.Add 要 **TopoDS_Shell**(不是 TopoDS_Shape)⇒ 显式转类型
    _mk_shell = getattr(TopoDS, "Shell_s", None) or TopoDS.Shell
    shell = _mk_shell(shells[0])
    mk = BRepBuilderAPI_MakeSolid()
    mk.Add(shell)
    solid = mk.Solid()

    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    writer.Transfer(solid, STEPControl_StepModelType.STEPControl_AsIs)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    status = writer.Write(args.out)
    if status != IFSelect_RetDone:
        print("  [FAIL] STEP 写不出去")
        return 1
    name = args.name or os.path.splitext(os.path.basename(args.mesh))[0]
    print("  ✓ %s: %d 三角面 ⇒ 缝合壳 ⇒ STEP %d 实体· %.1f KB"
          % (name, n_face, len(shells), os.path.getsize(args.out) / 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
