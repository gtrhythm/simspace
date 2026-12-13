# -*- coding: utf-8 -*-
"""**OCCT 布尔后端**：把生成器的 `Solid` 布尔树用 OCCT 求值 ⇒ 产出**天然封闭**的 STL。

> **为什么**：生成器自研的多面体求值器切分拼接面片后**不做缝合** ⇒ 相交处留 T 形接缝与洞
> ⇒ 打印 STL 不封闭（实测 34 件走预览档的打印件有体不封闭，见各台 gaps.md G15）。
> ⇒ 用 OCCT 布尔（Fuse/Cut）求值同样的布尔树 ⇒ 得到**真正的 B-rep 实体** ⇒ 三角化后**天然封闭**。

用法（在生成器里）：
    from occt_solid import solid_to_stl
    solid_to_stl(solid, path)      # ⇒ (面数, 体积)

**纪律**：OCCT 结果与自研结果**可能有微小差异**（不同的三角化/公差）⇒
写出的 STL 会让声明哈希失效 ⇒ 需重跑 `refresh_source_hashes.py` + 制造包 + 闭环（链里已具备）。
"""
import math
import os
import sys

# 生成的 Solid 类要通过参数传进来（避免与生成器耦合）
# occt_solid.eval_solid(solid, SolidCls) —— SolidCls 提供 box/cyl/prism 的参数


def _gp(x, y, z):
    from OCP.gp import gp_Pnt
    return gp_Pnt(float(x), float(y), float(z))


def _vec(a, b):
    from OCP.gp import gp_Vec
    return gp_Vec(float(b[0] - a[0]), float(b[1] - a[1]), float(b[2] - a[2]))


def _poly_face(poly, axis):
    """凸多边形 → 面(可含孔:由 poly.holes 提供)"""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
    from OCP.gp import gp_Pnt
    mp = BRepBuilderAPI_MakePolygon()
    for v in poly.v:
        mp.Add(gp_Pnt(float(v[0]), float(v[1]), float(v[2])))
    mp.Close()
    face = BRepBuilderAPI_MakeFace(mp.Wire(), True).Face()
    return face


def _prism_face(prof, z0, z1, axis="z"):
    """带孔多边形拉伸成体(用面 + 拉伸)。

    ★ 轮廓所在平面随 axis 变：z→(x,y) · x→(y,z) · y→(x,z)
    """
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Pnt, gp_Vec
    # (u,v) → 三维点(按 axis 选平面)
    if axis == "x":
        _pt = lambda u, v, w: (w, u, v)
    elif axis == "y":
        _pt = lambda u, v, w: (u, w, v)
    else:
        _pt = lambda u, v, w: (u, v, w)
    outer = BRepBuilderAPI_MakePolygon()
    for v in prof["outer"]:
        p3 = _pt(float(v[0]), float(v[1]), 0.0)
        outer.Add(gp_Pnt(p3[0], p3[1], p3[2]))
    outer.Close()
    face = BRepBuilderAPI_MakeFace(outer.Wire(), True).Face()
    # 孔:在同一面上挖
    if prof.get("holes"):
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCP.TopTools import TopTools_ListOfShape
        wires = TopTools_ListOfShape()
        wires.Append(face.Wire())
        for h in prof["holes"]:
            hp = BRepBuilderAPI_MakePolygon()
            for v in h:
                p3 = _pt(float(v[0]), float(v[1]), 0.0)
                hp.Add(gp_Pnt(p3[0], p3[1], p3[2]))
            hp.Close()
            wires.Append(hp.Wire())
        mk = BRepBuilderAPI_MakeFace(wires, True)
        face = mk.Face()
    # 沿轴向拉伸:face 建在垂直于该轴的平面上 ⇒ 用 gp_Vec 拉伸
    d = {"z": (0, 0, 1), "x": (1, 0, 0), "y": (0, 1, 0)}.get(axis, (0, 0, 1))
    vec = gp_Vec(d[0] * (z1 - z0), d[1] * (z1 - z0), d[2] * (z1 - z0))
    mk = BRepPrimAPI_MakePrism(face, vec)
    return mk.Shape()


def eval_solid(solid, SolidCls):
    """Solid 布尔树 → OCCT TopoDS_Shape"""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse, BRepAlgoAPI_Cut
    k = solid.kind
    if k == "box":
        from OCP.gp import gp_Pnt
        shp = BRepPrimAPI_MakeBox(gp_Pnt(solid.x0, solid.y0, solid.z0),
                                  gp_Pnt(solid.x1, solid.y1, solid.z1)).Shape()
        return shp
    if k == "cyl":
        from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt     # ★ gp_Pnt 必须在这里导入(否则被当局部变量)
        seg = int(getattr(solid, "seg", 24))
        if solid.axis == "z":
            ax = gp_Ax2(gp_Pnt(solid.c1, solid.c2, solid.a0), gp_Dir(0, 0, 1))
            h = solid.a1 - solid.a0
        elif solid.axis == "x":
            ax = gp_Ax2(gp_Pnt(solid.a0, solid.c1, solid.c2), gp_Dir(1, 0, 0))
            h = solid.a1 - solid.a0
        else:
            ax = gp_Ax2(gp_Pnt(solid.c1, solid.a0, solid.c2), gp_Dir(0, 1, 0))
            h = solid.a1 - solid.a0
        shp = BRepPrimAPI_MakeCylinder(ax, solid.r, h).Shape()
        return shp
    if k in ("prism", "extrude"):
        prof = solid.prof
        # 形态 ①:dict{outer, holes}  形态 ②:[(u,v), ...] 列表(无孔)
        if hasattr(prof, "outer"):
            prof = {"outer": list(prof.outer), "holes": list(getattr(prof, "holes", []) or [])}
        elif isinstance(prof, (list, tuple)):
            prof = {"outer": [(float(u), float(v)) for u, v in prof], "holes": []}
        else:
            raise ValueError("prism 轮廓形态不支持: %r" % type(prof))
        return _prism_face(prof, solid.a0, solid.a1, getattr(solid, "axis", "z"))
    if k == "union":
        a = eval_solid(solid.a, SolidCls)
        b = eval_solid(solid.b, SolidCls)
        op = BRepAlgoAPI_Fuse(a, b)
        op.Build()
        return op.Shape()
    if k == "diff":
        a = eval_solid(solid.a, SolidCls)
        b = eval_solid(solid.b, SolidCls)
        # ★ OCCT 的 `BRepAlgoAPI_Cut(S1, S2)` = **S1 \ S2** ⇒ (a 被 b 挖) ⇒ 传 (a, b)
        op = BRepAlgoAPI_Cut(a, b)
        op.Build()
        if not op.IsDone():
            raise RuntimeError("OCCT Cut 失败")
        return op.Shape()
    raise ValueError("Solid.kind 不支持: %r" % k)


def shape_to_tris(shape, lin=0.08, ang=0.35):
    """OCCT 实体 → (顶点, 三角面)"""
    import numpy as np
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    BRepMesh_IncrementalMesh(shape, lin, False, ang, True)
    V, F = [], []
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        face = TopoDS.Face(ex.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is not None:
            tr = loc.Transformation()
            base = len(V)
            for i in range(1, tri.NbNodes() + 1):
                p = tri.Node(i).Transformed(tr)
                V.append([p.X(), p.Y(), p.Z()])
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                F.append([base + a - 1, base + b - 1, base + c - 1])
        ex.Next()
    return np.array(V), np.array(F)


def solid_to_stl(solid, path, SolidCls=None, lin=0.08, ang=0.35):
    """Solid 布尔树 → 写 STL(毫米)⇒ (面数, 体积)"""
    import numpy as np
    import struct
    shape = eval_solid(solid, SolidCls)
    V, F = shape_to_tris(shape, lin, ang)
    if len(F) == 0:
        raise RuntimeError("OCCT 求值后没有三角面")
    # 中心化 + Z 归零(与生成器 write_stl 的口径一致:原点底面中心)
    lo = V.min(axis=0)
    hi = V.max(axis=0)
    V = V.copy()
    V[:, 0] -= (lo[0] + hi[0]) / 2.0
    V[:, 1] -= (lo[1] + hi[1]) / 2.0
    V[:, 2] -= lo[2]
    tris = V[F]                      # (n,3,3)
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = n / np.where(ln < 1e-12, 1.0, ln)
    header = b"SIMSPACE OCCT solid (mm)".ljust(80, b"\0")
    with open(path, "wb") as f:
        f.write(header)
        f.write(struct.pack("<I", len(tris)))
        rec = np.zeros((len(tris), 50), dtype=np.uint8)
        rec[:, 0:12] = n.astype("<f4").view(np.uint8).reshape(len(tris), 12)
        rec[:, 12:48] = tris.astype("<f4").view(np.uint8).reshape(len(tris), 36)
        f.write(rec.tobytes())
    # ★ 体积用 **OCCT 自己算**(GProp on the B-rep)⇒ 网格散度公式在面朝向不一致时会算错
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    vol = abs(float(props.Mass()))
    return len(tris), vol
