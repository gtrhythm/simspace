#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_step_flap.py —— 装配 STEP 试产(60 实体 = 45 自制真几何 + 15 外购装配代理)。

口径:
  * 45 自制件 = OCCT 真几何(轮廓面拉伸 + 通孔减 + 盲槽挖,与 build_meshes_true.py 同一条链路);
  * 15 件外购 = **装配代理几何**(盘/矩形棱柱,来自 design/parts.json outline —— 显式标注,非厂商真几何);
  * 5 件外购(rect 代理销/轴)按四台体例不建模 ⇒ 60 实体,不是 65(assets/manifest.json
    not_modeled_by_convention 同一口径);
  * 每件实体的**世界位姿** = 空间成员 pose(= design origin/1000),与门禁/渲染同一真源。

用法:python3 apps/flap-plane/tools/build_step_flap.py [--out PATH]
默认输出:apps/flap-plane/manufacturing/step/flap-plane-assembly.step
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "geom"))
sys.path.insert(0, HERE)

import parts_geom as pg
from build_meshes_true import PLANE, _P, build_solid  # 同一条几何链路
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeCylinder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.gp import gp_Pnt, gp_Dir, gp_Ax2, gp_Pln, gp_Vec
from OCP.TopoDS import TopoDS_Compound
from OCP.BRep import BRep_Builder
from OCP.STEPControl import STEPControl_Writer, STEPControl_StepModelType


def proxy_solid(p):
    """外购件的**装配代理几何**(盘/矩形棱柱,无孔布尔 —— 代理口径,显式非厂商真几何)。"""
    part = pg.Part(p)
    uax, vax, wax = PLANE[part.plane]
    t = part.thickness
    P = _P(tuple(part.origin), uax, vax, wax)
    poly = BRepBuilderAPI_MakePolygon()
    for (u, v) in part.outline:
        poly.Add(P(u, v))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*part.origin), gp_Dir(*wax)),
                                   poly.Wire(), True).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(wax[0] * t, wax[1] * t, wax[2] * t)).Shape()


def main():
    # ★ 落位口径(Lead 拍板,2026-12-27):装配 STEP 不进 git —— 顶层 artifacts/<app>/
    #   (.gitignore 既有规矩,派生产物由导出同步带走);覆盖源树冻结副本(本仓可复现生成)。
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else \
        os.path.normpath(os.path.join(APP, "..", "..", "artifacts", "flap-plane",
                                      "step", "flap-plane-assembly.step"))
    doc = json.load(open(os.path.join(APP, "design", "parts.json"), encoding="utf-8"))
    manifest = json.load(open(os.path.join(APP, "assets", "manifest.json"), encoding="utf-8"))
    modeled = {a["part_id"] for a in manifest["assets"]}
    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    n_self = n_proxy = 0
    for p in doc["parts"]:
        if p["id"] not in modeled:
            continue  # 5 件按体例不建模(口径见 manifest not_modeled_by_convention)
        if p.get("material") == "ply":
            shape, _, _ = build_solid(pg.Part(p))
            n_self += 1
        else:
            shape = proxy_solid(p)
            n_proxy += 1
        builder.Add(compound, shape)
    writer = STEPControl_Writer()
    writer.Transfer(compound, STEPControl_StepModelType.STEPControl_AsIs)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    writer.Write(out)
    size = os.path.getsize(out)
    print("装配 STEP:%d 实体(自制真几何 %d + 外购代理 %d;5 件按体例不建模)"
          % (n_self + n_proxy, n_self, n_proxy))
    print("文件:%s(%.1f MB)" % (out, size / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
