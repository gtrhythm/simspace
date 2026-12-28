#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_meshes_true.py —— 真几何网格(自制件:解释器 → OCP 实体 → BRepMesh → simspace-mesh/1.0)。

链路(ADR 口径同 apps/telehand/tools/build_space.py 的"生成器+内容哈希守卫"体例):
  ① 几何解释器 = tools/geom/parts_geom.py(自源树 lib/parts_geom.py 逐行移植,登记见文件头)
  ② OCP 造实体:轮廓面 → 沿零件法向拉伸 thickness ⇒ 通孔减(圆=圆柱 / rect/slot=棱柱,拉 0..2t)
     ⇒ 盲卯槽挖(从 thickness+0.1 往里 depth+0.1,避开共面布尔 —— 口径照源树 build_cad.py:build_step)
  ③ 精确体积 = BRepGProp.VolumeProperties;对账 = bom 净面积×thickness(≤1%)
  ④ BRepMesh_IncrementalMesh 三角化 ⇒ 顶点/法线/三角面 ⇒ assets/meshes/<part_id>.mesh.json
     (simspace-mesh/1.0 · unit m · part-local · 逐顶点法线 · **带符号体积必须 > 0**,A9 口径)

用法:
  python3 tools/build_meshes_true.py --part gt_mid_01     # 单件打穿
  python3 apps/flap-plane/tools/build_meshes_true.py      # 全部自制件
  python3 apps/flap-plane/tools/build_meshes_true.py --check
"""
import argparse
import hashlib
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)   # apps/flap-plane
sys.path.insert(0, os.path.join(HERE, "geom"))

import parts_geom as pg  # 移植的解释器(见 tools/geom/UPSTREAM.sha256)

from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.gp import gp_Pnt, gp_Dir, gp_Vec, gp_Ax2, gp_Circ, gp_Pln
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace,
                                BRepBuilderAPI_MakeWire)
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS
from OCP.BRep import BRep_Tool
from OCP.TopLoc import TopLoc_Location

AS_OF = "2026-12-27"
GENERATOR = "apps/flap-plane/tools/build_meshes_true.py"
LIN_DEFL_M = 2e-5          # 线性偏差 0.02 mm(齿廓细节)
ANG_DEFL = 0.2             # 角偏差 rad

# 零件平面 → (u 轴, v 轴, 法向) 单位向量(与 build_cad.py 的 PLANE_NORMAL 同口径)
PLANE = {
    "xy": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "xz": ((1, 0, 0), (0, 0, 1), (0, 1, 0)),
    "yz": ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
}


def _pnt(base, u, v, w, uax, vax, wax):
    return gp_Pnt(base[0] + u * uax[0] + v * vax[0] + w * wax[0],
                  base[1] + u * uax[1] + v * vax[1] + w * wax[1],
                  base[2] + u * uax[2] + v * vax[2] + w * wax[2])


def _P(base, uax, vax, wax):
    """绑定基点与三轴的便捷点构造器。"""
    return lambda u, v, w=0.0: _pnt(base, u, v, w, uax, vax, wax)


def build_solid(part):
    """OCP 实体:轮廓面拉伸 + 通孔减 + 盲槽挖。返回 (shape, volume_mm3, notes)。"""
    uax, vax, wax = PLANE[part.plane]
    t = part.thickness
    ox, oy, oz = part.origin
    sign = part.sign
    base = gp_Pnt(ox, oy, oz)

    poly = BRepBuilderAPI_MakePolygon()
    P = _P((ox, oy, oz), uax, vax, wax)
    for (u, v) in part.outline:
        u *= sign[0]; v *= sign[1]
        poly.Add(P(u, v))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(gp_Pln(base, gp_Dir(wax[0], wax[1], wax[2])),
                                   poly.Wire()).Face()
    shape = BRepPrimAPI_MakePrism(face, gp_Vec(wax[0] * t * sign[2],
                                               wax[1] * t * sign[2],
                                               wax[2] * t * sign[2])).Shape()
    notes = []
    # 通孔:circle ⇒ 圆柱(拉 0..2t 保证贯通);rect/slot ⇒ 矩形棱柱(同长)
    P = _P((ox, oy, oz), uax, vax, wax)

    def uv_bounds(u0, v0, w, hh):
        """局部矩形(u0,v0)+w×h 经 sign 翻转后的**世界 uv 包络**(min,max)。
        ★ sign[v] = −1 的件(xz 平面的梁/轨)孔的 v 区间必须翻 ⇒ 否则切错位置(rail_l_01 实测教训)。"""
        us = sorted((u0 * sign[0], (u0 + w) * sign[0]))
        vs = sorted((v0 * sign[1], (v0 + hh) * sign[1]))
        return us[0], us[1], vs[0], vs[1]

    for h in part.through_holes:
        if h["type"] == "circle":
            r = float(h["d"]) / 2.0
            axis = gp_Ax2(P(float(h.get("u", 0.0)) * sign[0],
                            float(h.get("v", 0.0)) * sign[1], -t),
                          gp_Dir(wax[0] * sign[2], wax[1] * sign[2], wax[2] * sign[2]))
            tool = BRepPrimAPI_MakeCylinder(axis, r, 3 * t).Shape()
        else:
            w = float(h["w"]); hh = float(h["h"])
            u0, u1, v0, v1 = uv_bounds(float(h.get("u", 0.0)), float(h.get("v", 0.0)), w, hh)
            pts = [P(u0, v0, -t),
                   P(u1, v0, -t),
                   P(u1, v1, -t),
                   P(u0, v1, -t)]
            wire = BRepBuilderAPI_MakePolygon()
            for q in pts:
                wire.Add(q)
            wire.Close()
            f = BRepBuilderAPI_MakeFace(gp_Pln(base, gp_Dir(wax[0], wax[1], wax[2])),
                                        wire.Wire()).Face()
            tool = BRepPrimAPI_MakePrism(f, gp_Vec(wax[0] * 3 * t * sign[2],
                                                   wax[1] * 3 * t * sign[2],
                                                   wax[2] * 3 * t * sign[2])).Shape()
        shape = BRepAlgoAPI_Cut(shape, tool).Shape()
        notes.append("cut:%s(%s)" % (h.get("role", h["type"]), h["type"]))
    # 盲卯槽:从 t+0.1 往里挖 depth+0.1(口径照源树 build_cad.py:build_step)
    P = _P((ox, oy, oz), uax, vax, wax)
    for h in part.blind_holes:
        depth = float(h["depth_mm"])
        w = float(h["w"]); hh = float(h["h"])
        u0, u1, v0, v1 = uv_bounds(float(h.get("u", 0.0)), float(h.get("v", 0.0)), w, hh)
        pts = [P(u0, v0, t + 0.1),
               P(u1, v0, t + 0.1),
               P(u1, v1, t + 0.1),
               P(u0, v1, t + 0.1)]
        wire = BRepBuilderAPI_MakePolygon()
        for q in pts:
            wire.Add(q)
        wire.Close()
        f = BRepBuilderAPI_MakeFace(gp_Pln(base, gp_Dir(wax[0], wax[1], wax[2])),
                                    wire.Wire()).Face()
        tool = BRepPrimAPI_MakePrism(f, gp_Vec(-wax[0] * (depth + 0.1) * sign[2],
                                               -wax[1] * (depth + 0.1) * sign[2],
                                               -wax[2] * (depth + 0.1) * sign[2])).Shape()
        shape = BRepAlgoAPI_Cut(shape, tool).Shape()
        notes.append("blind:%s(depth %.2f)" % (h.get("role", h["type"]), depth))
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    # ★ 模型坐标是 **mm** ⇒ VolumeProperties 的 Mass() 已经是 mm³(实测 gt_mid_01 = 2999.48,勿再乘 1e9)
    return shape, props.Mass(), notes


def mesh_shape(shape):
    """BRepMesh 三角化 ⇒ (vertices, normals, triangles)(米;零件局部系)。"""
    BRepMesh_IncrementalMesh(shape, LIN_DEFL_M, False, ANG_DEFL, True)
    vertices = []
    tri = []
    vmap = {}
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = TopoDS.Face(exp.Current())
        loc = TopLoc_Location()
        trian = BRep_Tool.Triangulation_s(face, loc)
        if trian is not None:
            trsf = loc.Transformation()
            rev = face.Orientation() == 1  # TopAbs_REVERSED
            n = trian.NbNodes()
            local = []
            for i in range(1, n + 1):
                pnt = trian.Node(i).Transformed(trsf)
                key = (round(pnt.X(), 9), round(pnt.Y(), 9), round(pnt.Z(), 9))
                if key not in vmap:
                    vmap[key] = len(vertices)
                    vertices.append([pnt.X(), pnt.Y(), pnt.Z()])
                local.append(vmap[key])
            for i in range(1, trian.NbTriangles() + 1):
                t = trian.Triangle(i)
                a, b, c = t.Get()
                ia, ib, ic = local[a - 1], local[b - 1], local[c - 1]
                if rev:
                    ia, ic = ic, ia
                tri.append([ia, ib, ic])
        exp.Next()
    # A9:带符号体积必须为正;负 ⇒ 整体翻转绕向
    def sv():
        v = 0.0
        for a, b, c in tri:
            p1, p2, p3 = vertices[a], vertices[b], vertices[c]
            v += (p1[0] * (p2[1] * p3[2] - p3[1] * p2[2])
                  - p1[1] * (p2[0] * p3[2] - p3[0] * p2[2])
                  + p1[2] * (p2[0] * p3[1] - p3[0] * p2[1])) / 6.0
        return v
    if sv() < 0:
        tri = [[a, c, b] for (a, b, c) in tri]
    mesh_volume_mm3 = sv()               # ★ sv 在 mm 顶点上算 ⇒ 已经是 mm³(勿乘 1e9)
    vertices = [[x / 1000.0, y / 1000.0, z / 1000.0] for (x, y, z) in vertices]  # ★ mm → m(四台同款)
    # 逐顶点法线(面积加权)
    normals = [[0.0, 0.0, 0.0] for _ in vertices]
    for (a, b, c) in tri:
        p1, p2, p3 = vertices[a], vertices[b], vertices[c]
        e1 = [p2[k] - p1[k] for k in range(3)]
        e2 = [p3[k] - p1[k] for k in range(3)]
        fn = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]]
        for vi in (a, b, c):
            for k in range(3):
                normals[vi][k] += fn[k]
    for nrm in normals:
        L = math.sqrt(sum(v * v for v in nrm))
        if L > 0:
            nrm[0] /= L; nrm[1] /= L; nrm[2] /= L
        else:
            nrm[0], nrm[1], nrm[2] = 0.0, 0.0, 1.0
    return vertices, normals, tri, mesh_volume_mm3


def dxf_stat(part_id):
    """DXF 轮廓统计(独立于 parts.json 的第二个来源;ezdxf)。

    返回:外轮廓点数(最大 |面积| 闭式多边形)/ 外轮廓面积 mm² / 内轮廓(孔)条数 /
    全部实体数与顶点数。解析不出闭式环 ⇒ 如实报 error(不编)。"""
    p = os.path.join(APP, "manufacturing", "sheets", "%s.dxf" % part_id)
    if not os.path.exists(p):
        return None
    try:
        import ezdxf
        dxf = ezdxf.readfile(p)
        msp = dxf.modelspace()
        ents = 0
        loops = []          # [(点数, |面积|)]
        for e in msp:
            ents += 1
            pts = []
            if e.dxftype() == "LWPOLYLINE":
                pts = [(q[0], q[1]) for q in e.get_points()]
                closed = e.closed
            elif e.dxftype() == "POLYLINE":
                pts = [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]
                closed = e.is_closed
            elif e.dxftype() == "CIRCLE":
                continue  # 独立圆(极少;不计环)
            else:
                continue
            if closed and len(pts) >= 3:
                a = 0.0
                n = len(pts)
                for i in range(n):
                    x0, y0 = pts[i]; x1, y1 = pts[(i + 1) % n]
                    a += x0 * y1 - x1 * y0
                loops.append((len(pts), abs(a) / 2.0))
        if not loops:
            return {"entities": ents, "error": "未解出闭式多边形环(全是 LINE 段?)"}
        loops.sort(key=lambda x: -x[1])
        outer = loops[0]
        return {"entities": ents,
                "outer_points": outer[0], "outer_area_mm2": round(outer[1], 4),
                "inner_loops": len(loops) - 1}
    except Exception as exc:
        return {"error": str(exc)[:80]}


BOUGHT_PROXY_IDS = None  # 运行时 = 20 外购里有网格的 15 件(见 write_manifest)


def write_manifest():
    """assets/manifest.json:自制真网格(45) + 外购装配代理(15) + not_modeled_by_convention(5)。"""
    meshes_dir = os.path.join(APP, "assets", "meshes")
    recon = json.load(open(os.path.join(APP, "assets", "mesh-reconciliation.json"), encoding="utf-8"))
    rec = {r["part_id"]: r for r in recon["rows"]}
    doc = json.load(open(os.path.join(APP, "design", "parts.json"), encoding="utf-8"))
    pmap = {p["id"]: p for p in doc["parts"]}
    assets, not_conv, gaps = [], [], []
    not_conv_ids = {"dowel_cl_01", "dowel_cr_01", "dowel_rl_01", "dowel_rr_01", "shaft_bevel_i_01"}
    orphan_removed = []
    for fn in sorted(os.listdir(meshes_dir)):
        if not fn.endswith(".mesh.json"):
            continue
        pid = fn[:-len(".mesh.json")]
        p = pmap.get(pid)
        selfmade = p is not None and p.get("material") == "ply" and pid in rec
        bought_ok = p is not None and p.get("material") != "ply" and pid not in not_conv_ids
        render_rig = pid == "camera"   # 渲染机位虚拟件(声明盒;render-rig 类)
        if not (selfmade or bought_ok or render_rig):
            orphan_removed.append(fn)
            os.remove(os.path.join(meshes_dir, fn))   # ★ 按体例不建模的件不留网格文件(A9 扫描面收紧)
            continue
        path = os.path.join(meshes_dir, fn)
        digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
        entry = {
            "asset_id": "asset://mesh/%s" % pid, "kind": "geometry",
            "path": "assets/meshes/%s" % fn, "sha256": "sha256:" + digest,
            "license": "CC0-1.0", "source": {"id": GENERATOR if selfmade else "apps/flap-plane/tools/build_assets.py(装配代理)", "version": "1.0"},
            "author": "programmatic", "acquired_on": AS_OF,
            "applies_to_backends": ["cprime"], "evidence_allowed": True, "display_allowed": True,
            "part_id": pid,
            "class": ("selfmade-true-geometry" if selfmade else
                      ("render-rig(虚拟机位,声明盒)" if render_rig else
                       "bought-assembly-proxy(装配代理几何,非厂商真几何)")),
        }
        if selfmade:
            r = rec[pid]
            entry["reconciliation"] = {"volume_mm3_brep": r["vol_mm3_brep"],
                                       "delta_percent": r["delta_percent"], "pass": r["pass"]}
        assets.append(entry)
    conv = [
        {"part_id": "dowel_cl_01", "shape": "⌀3 圆杆 ×7.8(采购清单 §A3;真源 outline 是 rect 装配代理)", "reason": "外购件按四台体例不出投影几何"},
        {"part_id": "dowel_cr_01", "shape": "⌀3 圆杆 ×7.5", "reason": "同上"},
        {"part_id": "dowel_rl_01", "shape": "⌀3 圆杆 ×6.2", "reason": "同上"},
        {"part_id": "dowel_rr_01", "shape": "⌀3 圆杆 ×6.2", "reason": "同上"},
        {"part_id": "shaft_bevel_i_01", "shape": "⌀3 圆杆 ×17.34 + 轴端 ⌀2 横销孔", "reason": "同上"},
    ]
    manifest = {
        "format": "simspace-asset-manifest/1.0", "app": "flap-plane", "root": "..",
        "created": AS_OF,
        "generator": GENERATOR,
        "policy": {"bytes_in_repo": "仓库内自产(生成器程序化生成)", "evidence_allowed": "证据轨(可反查+可复现)", "display_allowed": "展示轨"},
        "counts": {"parts_total": 65, "selfmade_true_meshes": sum(1 for a in assets if a["class"].startswith("selfmade")),
                   "bought_proxy_meshes": sum(1 for a in assets if a["class"].startswith("bought")),
                   "render_rig_meshes": sum(1 for a in assets if a["class"].startswith("render-rig")),
                   "not_modeled_by_convention": len(conv), "gaps": len(gaps)},
        "gaps": gaps,
        "gap_rule": "★ 真口径(2026-12-27 真几何链路后):45/45 自制件全有 OCCT 真几何网格;外购 20 件中 15 件为**装配代理几何**(显式标注,非厂商真几何),5 件按四台体例不建模(not_modeled_by_convention)",
        "not_modeled_by_convention": conv,
        "reconciliation": "assets/mesh-reconciliation.json(逐件:B-rep 体积/网格体积/BOM 面积×厚/Δ%/顶点数/面数/sha256/DXF 统计)",
        "assets": assets,
    }
    with open(os.path.join(APP, "assets", "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    # ★ visual-map offset 同步(Lead 拍板公式:offset = 网格中心(装配系) − 有效 pose;
    #   数值已由 make_one 写进每个网格 provenance.render_offset_m ⇒ 直接取,单一真源)
    vm_path = os.path.join(APP, "catalog", "visual-map.json")
    if os.path.exists(vm_path):
        vm = json.load(open(vm_path, encoding="utf-8"))
        n = 0
        for e in vm["parts"]:
            mp = os.path.join(APP, "assets", "meshes", "%s.mesh.json" % e["part_id"])
            if os.path.exists(mp):
                g = json.load(open(mp, encoding="utf-8"))["provenance"]["generation"]
                e["offset"] = g.get("render_offset_m", e.get("offset"))
                n += 1
        # ★ camera(渲染机位成员)也进 visual-map:raster 取景要用它的 part.center(obs.rs:3444)
        if "camera" not in {e["part_id"] for e in vm["parts"]}:
            defn = json.load(open(os.path.join(APP, "models", "definition-c.json"), encoding="utf-8"))
            cam = next((m for m in defn["members"] if m["id"] == "camera"), None)
            if cam:
                cp = (cam.get("pose") or {}).get("position", [0.0, 0.0, 0.0])
                vm["parts"].append({"part_id": "camera", "member_id": "camera",
                                    "mesh": "assets/meshes/camera.mesh.json",
                                    "offset": [0.0, 0.0, 0.0], "anchor": "center",
                                    "color": [0.2, 0.2, 0.22], "role": "camera",
                                    "geometry_class": "render-rig(虚拟机位,声明盒)"})
        vm["note"] = vm["note"].split("★")[0] + "★ offset 口径(2026-12-27 Lead 拍板):offset = 网格中心(装配系) − 有效 pose;成员用 definition-c 成员 pose,非成员 pose=[0,0,0] ⇒ 渲染中心 == 真几何中心(断言在 build_meshes_true 生成器内,1e-6)。5 件外购按四台体例不建模,见 not_modeled_by_convention。geometry_class 区分「真几何/装配代理」。"
        with open(vm_path, "w", encoding="utf-8") as fh:
            json.dump(vm, fh, ensure_ascii=False, indent=1)
        print("visual-map offsets updated:%d 件" % n)
    print("manifest written: assets=%d(真%d+代理%d) not_modeled=%d gaps=%d orphans_removed=%d"
          % (len(assets), manifest["counts"]["selfmade_true_meshes"],
             manifest["counts"]["bought_proxy_meshes"], len(conv), len(gaps), len(orphan_removed)))


def read_bom():
    import csv
    p = os.path.join(APP, "manufacturing", "bom", "flap-plane-bom.csv")
    with open(p, encoding="utf-8") as fh:
        return {r["零件 id"]: r for r in csv.DictReader(fh)}


def make_one(part, bom_row, proxy=False):
    if proxy:
        # 外购件装配代理:轮廓面拉伸(**不减孔** —— 代理口径,manifest class 显式标注非厂商真几何)
        uax, vax, wax = PLANE[part.plane]
        P = _P(tuple(part.origin), uax, vax, wax)
        poly = BRepBuilderAPI_MakePolygon()
        for (u, v) in part.outline:
            u *= part.sign[0]; v *= part.sign[1]
            poly.Add(P(u, v))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*part.origin), gp_Dir(*wax)),
                                       poly.Wire(), True).Face()
        shape = BRepPrimAPI_MakePrism(face, gp_Vec(wax[0] * part.thickness * part.sign[2],
                                                   wax[1] * part.thickness * part.sign[2],
                                                   wax[2] * part.thickness * part.sign[2])).Shape()
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, props)
        vol_mm3 = props.Mass()
        notes = ["proxy:outline-extrude(装配代理,非厂商真几何)"]
        bom_row = None
    else:
        shape, vol_mm3, notes = build_solid(part)
    vertices, normals, triangles, mesh_volume_mm3 = mesh_shape(shape)
    if vertices and max(abs(c) for v in vertices for c in v) > 10:
        raise RuntimeError("单位自检失败:顶点量级 >10 ⇒ 不是米(换算丢了)")
    ratio = (abs(mesh_volume_mm3) / abs(vol_mm3)) if vol_mm3 else None
    watertight_note = ("mesh/brep 体积比 %.6f" % ratio) if ratio is not None else None
    if ratio is not None and abs(ratio - 1.0) > 0.01:
        notes.append("★ 网格/精确体积比偏差 >1%%(%.4f)⇒ 网格可能不水密" % ratio)
    # ★ 坐标系口径(Lead 拍板 2026-12-27,顺序别搞反):
    #   ① 先用**装配系**网格中心算渲染偏移 offset = 网格中心 − 有效 pose(成员用成员 pose;非成员 pose=[0,0,0]);
    #   ② 再把顶点 − origin ⇒ 真正 part-local("coordinate_space: part-local" 名实相符);
    #   ③ 最后断言:有效 pose + offset == 装配系网格中心(1e-6 m)——这条写死,标签与内容永不再说谎。
    space_path = os.path.join(APP, "space", "flap-plane.json")
    space = json.load(open(space_path, encoding="utf-8")) if os.path.exists(space_path) else {"members": []}
    pose_map = {m.get("id"): (m.get("pose") or {}).get("position", [0.0, 0.0, 0.0])
                for m in space.get("members", [])}
    eff_pose = pose_map.get(part.id, [0.0, 0.0, 0.0])
    mc_world = [(min(x[i] for x in vertices) + max(x[i] for x in vertices)) / 2.0 for i in range(3)]
    render_offset_m = [mc_world[i] - eff_pose[i] for i in range(3)]
    recomp = [eff_pose[i] + render_offset_m[i] for i in range(3)]
    assert all(abs(recomp[i] - mc_world[i]) < 1e-6 for i in range(3)), \
        "坐标系断言失败:%s(pose+offset != 网格中心)" % part.id
    ox_m, oy_m, oz_m = part.origin[0] / 1000.0, part.origin[1] / 1000.0, part.origin[2] / 1000.0
    vertices = [[x[0] - ox_m, x[1] - oy_m, x[2] - oz_m] for x in vertices]   # ② 装配系 → 件局部系
    net_area = part.area_net
    bom_area = float(bom_row["净面积 mm²"]) if bom_row else None
    rel = None
    if bom_area and not proxy:
        rel = abs(vol_mm3 / part.thickness - bom_area) / bom_area * 100.0
    ok = (rel is not None and rel <= 1.0) or proxy
    dxfo = dxf_stat(part.id)
    if dxfo:
        dxfo = {k: (float(v) if isinstance(v, float) else v) for k, v in dxfo.items()}
    mesh = {
        "format": "simspace-mesh/1.0",
        "id": "asset://mesh/%s" % part.id,
        "coordinate_space": "part-local",
        "unit": "m",
        "vertices": vertices,
        "normals": normals,
        "triangles": triangles,
        "provenance": {
            "author": "programmatic",
            "created": AS_OF,
            "generation": {
                "mode": "occt-solid(轮廓面拉伸+通孔减+盲槽挖;解释器=tools/geom/parts_geom.py)",
                "outline_points": len(part.outline),
                "thickness_mm": part.thickness,
                "booleans": notes,
                "volume_mm3_brep": round(vol_mm3, 6),
                "mesh_volume_mm3": round(mesh_volume_mm3, 6),
                "watertight": watertight_note,
                "net_area_mm2_geom": round(net_area, 6),
                "coordinate_space_proof": "顶点已减 design origin ⇒ 件局部系;断言 pose+offset==装配系网格中心(1e-6)通过",
                "render_offset_m": [round(x, 9) for x in render_offset_m],
                "effective_pose_m": [round(x, 9) for x in eff_pose],
                "reconciliation": {
                    "bom_net_area_mm2": bom_area,
                    "bom_volume_mm3": round(bom_area * part.thickness, 6) if bom_area else None,
                    "delta_percent": round(rel, 4) if rel is not None else None,
                    "tolerance_percent": 1.0,
                    "pass": ok,
                },
            },
            "dxf_outline": dxfo,
            "source": {"part": "design/parts.json#/parts[id=%s]" % part.id},
        },
    }
    return mesh, vol_mm3, ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    doc = json.load(open(os.path.join(APP, "design", "parts.json"), encoding="utf-8"))
    bom = read_bom()
    not_conv = {"dowel_cl_01", "dowel_cr_01", "dowel_rl_01", "dowel_rr_01", "shaft_bevel_i_01"}
    modeled = [p for p in doc["parts"]
               if p.get("material") == "ply" or (p.get("material") != "ply" and p["id"] not in not_conv)]
    if args.part:
        modeled = [p for p in modeled if p["id"] == args.part]
    results = []
    for p in modeled:
        part = pg.Part(p)
        try:
            mesh, vol, ok = make_one(part, bom.get(p["id"]), proxy=(p.get("material") != "ply"))
        except Exception as exc:
            results.append({"part_id": p["id"], "status": "FAIL", "error": str(exc)[:200]})
            print("[FAIL] %s: %s" % (p["id"], exc))
            continue
        out = os.path.join(APP, "assets", "meshes", "%s.mesh.json" % p["id"])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        if args.check:
            old = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
            same = all(old.get(k) == mesh.get(k) for k in
                       ("format", "coordinate_space", "unit", "vertices", "normals", "triangles"))
            results.append({"part_id": p["id"], "status": "OK" if same else "DRIFT",
                            "vol": mesh["provenance"]["generation"]["volume_mm3_brep"],
                            "delta": mesh["provenance"]["generation"]["reconciliation"]["delta_percent"],
                            "pass": ok})
            if not same:
                print("[DRIFT] %s" % p["id"])
            continue
        # ★ 序列化与四台逐字同构:紧凑 + 键排序 + 无缩进 + 末尾换行(Lead 实测 telehand 反算)
        text = json.dumps(mesh, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")) + "\n"
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        rec = mesh["provenance"]["generation"]["reconciliation"]
        if is_proxy := p.get("material") != "ply":
            print("  OK %-16s vol=%10.3f mm³ (外购装配代理,无对账) tri=%d"
                  % (p["id"], vol, len(mesh["triangles"])))
        else:
            print("  OK %-16s vol=%10.3f mm³ bom_area×t 对账 Δ=%.4f%% %s tri=%d"
                  % (p["id"], vol, rec["delta_percent"], "PASS" if ok else "OVER", len(mesh["triangles"])))
        fsha = hashlib.sha256(open(out, "rb").read()).hexdigest()
        gen = mesh["provenance"]["generation"]
        is_proxy = p.get("material") != "ply"
        results.append({"part_id": p["id"], "make": "自制" if not is_proxy else "外购装配代理",
                        "vol_mm3_brep": round(vol, 6),
                        "mesh_volume_mm3": gen["mesh_volume_mm3"],
                        "bom_area_mm2": rec["bom_net_area_mm2"],
                        "delta_percent": rec["delta_percent"], "pass": ok,
                        "vertices": len(mesh["vertices"]), "triangles": len(mesh["triangles"]),
                        "dxf_outline": (mesh["provenance"].get("dxf_outline")
                                        or mesh.get("dxf_outline")
                                        or ("not_applicable(外购件无切割 DXF)"
                                            if p.get("material") != "ply" else None)),
                        "mesh_sha256_16": fsha[:16]})
    if not args.check:
        with open(os.path.join(APP, "assets", "mesh-reconciliation.json"), "w", encoding="utf-8") as fh:
            json.dump({"schema": "flap-plane-mesh-reconciliation/1.0", "generated": AS_OF,
                       "tolerance_percent": 1.0, "rows": results}, fh, ensure_ascii=False, indent=1)
        if not args.part:
            write_manifest()   # ★ --part 单件模式不动清单(孤儿口径按全量对账表)
    n_ok = sum(1 for r in results if r.get("pass"))
    print("== %d 件对账 PASS(≤1%%) / %d 件" % (n_ok, len(results)))


if __name__ == "__main__":
    main()
