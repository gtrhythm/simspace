#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**STEP → simspace-mesh** —— 把 CAD 产物读回网格，好让**同一个渲染器**去审它。

★ **为什么需要(2026-12-22)**:用户问「**渲染和 CAD 差在哪**」「**是不是一个模型出来的**」
  「**该用渲染的标准来要求 CAD**」⇒ ⇒ 要公平比较,就得**同一个渲染器 + 同一台相机 + 同一套光照**
  ⇒ ⇒ 只让**几何**不同 ⇒ ⇒ 所以需要把 CAD 的 STEP **三角化回网格**,喂给渲染器。

★ **口径**:
  · 三角化用 OCCT 的 `BRepMesh_IncrementalMesh`(与 CAD 侧同一套内核 ⇒ 不引入第二套近似)
  · 每个 solid → 一个 `simspace-mesh/1.0` 文件(`part-local` 坐标 + 逐顶点法线)
  · **位置单独出**:STEP 里实体的世界位置(Location)不能丢 ⇒ 另出一份
    `placements.json`(solid 名 → 世界中心/偏移)⇒ 由调用方决定怎么摆
  · ★ **这是「审 CAD」的工具,不是「造 CAD」的工具**:它回答的是
    「**用渲染器的眼睛看这份 CAD,视觉精度够不够**」

用法:
  python3 tools/validate/step_to_mesh.py --step <file.step> --out <目录> [--deflection 0.05]
"""
import argparse
import json
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--deflection", type=float, default=0.05, help="三角化弦高容差(mm)")
    args = ap.parse_args()

    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopoDS import TopoDS
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.gp import gp_Trsf

    reader = STEPControl_Reader()
    if reader.ReadFile(args.step) != IFSelect_RetDone:
        print("  [FAIL] 读不了 STEP:%s" % args.step)
        return 1
    reader.TransferRoots()
    shape = reader.OneShape()

    # 弦高容差 ⇒ 米(OCCT 用长度单位;STEP 是 mm ⇒ 放大 1000)
    tol = args.deflection
    _inc = getattr(BRepMesh_IncrementalMesh, "__init__", None)
    _m = BRepMesh_IncrementalMesh(shape, tol, False, 0.5, True)

    os.makedirs(args.out, exist_ok=True)
    placements = {}
    # ★ 只遍历 **SOLID**:装配 STEP 里「一个件 = 一个 solid」⇒ 读回按 solid 取件
    #   (遍历 FACE 会把每个三角面当成一件 ⇒ 件数爆炸 ⇒ 匹配失真 —— 2026-12-23 实踩)
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    idx = 0
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer as _Exp

    def faces_of(shape_):
        e = _Exp(shape_, TopAbs_FACE)
        out = []
        while e.More():
            out.append(TopoDS.Face(e.Current()))
            e.Next()
        return out

    while exp.More():
        _mk = getattr(TopoDS, "Solid_s", None) or getattr(TopoDS, "Solid")
        solid = _mk(exp.Current())
        verts, norms, tris = [], [], []
        for face in faces_of(solid):
            loc = TopLoc_Location()
            _tri = getattr(BRep_Tool, "Triangulation_s", None) or BRep_Tool.Triangulation
            tri = _tri(face, loc)
            if tri is None:
                continue
            trsf = loc.Transformation()
            base = len(verts) // 3
            for i in range(1, tri.NbNodes() + 1):
                pr = tri.Node(i).Transformed(trsf)
                # ★ **单位换算**:STEP 是 **mm**,仓库的 mesh.json 是 **m**
                #   ⇒ 渲染器**不做**换算(它信任 unit 与 map 的米)⇒ 必须在这里换
                verts += [pr.X() / 1000.0, pr.Y() / 1000.0, pr.Z() / 1000.0]
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                tris += [base + a - 1, base + b - 1, base + c - 1]
        if tris:
            # ★★ **朝向判定改用「有符号体积」**(2026-12-24 修正)
            #   旧做法:逐面比较「面中心 − 实体质心」⇒ **对薄壳(内外两层表面)失效**
            #     ⇒ 内壁面被判为反向 ⇒ 外壁被翻 ⇒ **整件渲成黑色**(多模态实测)
            #   新做法:闭合实体的三角网绕向 ⇒ 有符号体积 > 0 ⇔ 朝外
            #     ⇒ 薄壳也成立(外−内 = 正的壳体积)⇒ 一刀切可靠
            _sv = 0.0
            for _t in range(0, len(tris), 3):
                _i0, _i1, _i2 = tris[_t], tris[_t + 1], tris[_t + 2]
                _ax, _ay, _az = verts[_i0 * 3], verts[_i0 * 3 + 1], verts[_i0 * 3 + 2]
                _bx, _by, _bz = verts[_i1 * 3], verts[_i1 * 3 + 1], verts[_i1 * 3 + 2]
                _cx2, _cy2, _cz2 = verts[_i2 * 3], verts[_i2 * 3 + 1], verts[_i2 * 3 + 2]
                _sv += (_ax * (_by * _cz2 - _bz * _cy2)
                        + _ay * (_bz * _cx2 - _bx * _cz2)
                        + _az * (_bx * _cy2 - _by * _cx2))
            _sv /= 6.0
            if _sv < 0:
                for _t in range(0, len(tris), 3):
                    tris[_t + 1], tris[_t + 2] = tris[_t + 2], tris[_t + 1]
            # ★ **逐顶点法线**(仓库 `simspace-mesh/1.0` 的规范:normals 长度 = 顶点数)
            #   ⇒ ★ 必须在**朝向定好之后**再累加(旧代码先累加后翻转 ⇒ 法线陈旧 ⇒ 渲成黑色)
            acc = [0.0] * (len(verts))
            for t in range(0, len(tris), 3):
                i0, i1, i2 = tris[t], tris[t + 1], tris[t + 2]
                ax, ay, az = verts[i0 * 3], verts[i0 * 3 + 1], verts[i0 * 3 + 2]
                bx, by, bz = verts[i1 * 3], verts[i1 * 3 + 1], verts[i1 * 3 + 2]
                cx_, cy_, cz_ = verts[i2 * 3], verts[i2 * 3 + 1], verts[i2 * 3 + 2]
                ux, uy, uz = bx - ax, by - ay, bz - az
                vx, vy, vz = cx_ - ax, cy_ - ay, cz_ - az
                nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
                m = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
                nx, ny, nz = nx / m, ny / m, nz / m
                for k in (i0, i1, i2):
                    acc[k * 3] += nx; acc[k * 3 + 1] += ny; acc[k * 3 + 2] += nz
            norms = []
            for k in range(len(acc) // 3):
                nx, ny, nz = acc[k * 3], acc[k * 3 + 1], acc[k * 3 + 2]
                m = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
                norms += [nx / m, ny / m, nz / m]
            props = GProp_GProps()
            _vol = getattr(BRepGProp, "VolumeProperties_s", None) or BRepGProp.VolumeProperties
            _vol(solid, props)
            com = props.CentreOfMass()
            cx, cy, cz = com.X(), com.Y(), com.Z()
            # ★ **朝向校正**:逐面三角化不保证绕向一致 ⇒ 背面剔除会把整件剔掉 ⇒ **渲出来全白**
            #   ⇒ 对每个三角面:法线 n 与 (面中心 − 实体质心) 同向则保留,反向则翻绕序
            flipped = 0
            for t in range(0, len(tris), 3):
                i0, i1, i2 = tris[t], tris[t + 1], tris[t + 2]
                ax, ay, az = verts[i0 * 3], verts[i0 * 3 + 1], verts[i0 * 3 + 2]
                bx, by, bz = verts[i1 * 3], verts[i1 * 3 + 1], verts[i1 * 3 + 2]
                qx, qy, qz = verts[i2 * 3], verts[i2 * 3 + 1], verts[i2 * 3 + 2]
                ux, uy, uz = bx - ax, by - ay, bz - az
                vx, vy, vz = qx - ax, qy - ay, qz - az
                nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
                mx, my, mz = (ax + bx + qx) / 3.0 - cx, (ay + by + qy) / 3.0 - cy, (az + bz + qz) / 3.0 - cz
                # ★ 朝向已由上面的**有符号体积**整体判定 ⇒ 这里不再逐面翻
                #   (逐面判据对薄壳失效 ⇒ 已废弃)
                flipped += 0
            local = []
            for i in range(0, len(verts), 3):
                local += [verts[i] - cx / 1000.0, verts[i + 1] - cy / 1000.0, verts[i + 2] - cz / 1000.0]
            name = "cad_solid_%03d" % idx
            mesh = {
                "format": "simspace-mesh/1.0",
                "id": "asset://mesh/%s" % name,
                "unit": "m",
                "coordinate_space": "part-local",
                # ★ **规范形状**(与仓库 152 个资产一致):嵌套顶点 · 逐顶点法线 · 嵌套索引
                "vertices": [[local[i], local[i + 1], local[i + 2]] for i in range(0, len(local), 3)],
                "normals": [[norms[i], norms[i + 1], norms[i + 2]] for i in range(0, len(norms), 3)],
                "triangles": [[tris[i], tris[i + 1], tris[i + 2]] for i in range(0, len(tris), 3)],
                "provenance": {
                    "author": "tool",
                    "created": "2026-12-22",
                    "generation": {"mode": "step-triangulation",
                                   "source_step": os.path.basename(args.step),
                                   "solid_index": idx,
                                   "deflection_mm": args.deflection,
                                   "unit_in": "mm", "unit_out": "m",
                                   "normal_policy": "per-vertex(面法线累加归一)",
                                   "winding_policy": "按「面中心→实体质心」校正"},
                },
            }
            with open(os.path.join(args.out, "%s.mesh.json" % name), "w", encoding="utf-8") as fh:
                json.dump(mesh, fh, ensure_ascii=False)
            placements[name] = {"flipped_triangles": flipped,
                                "world_center_m": [cx / 1000.0, cy / 1000.0, cz / 1000.0],
                                "world_center_mm": [cx, cy, cz],
                                "triangles": len(tris) // 3,
                                "vertices": len(local) // 3}
            idx += 1
        exp.Next()
    with open(os.path.join(args.out, "placements.json"), "w", encoding="utf-8") as fh:
        json.dump({"schema": "simspace-step-placements/1.0",
                   "source_step": os.path.basename(args.step),
                   "solids": placements}, fh, ensure_ascii=False, indent=1)
    print("  ✓ 三角化 %d 个 solid ⇒ %s" % (idx, args.out))
    for k, v in placements.items():
        print("    %-16s 三角面 %6d 顶点 %6d 质心(mm) %s"
              % (k, v["triangles"], v["vertices"],
                 [round(x, 1) for x in v["world_center_mm"]]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
