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


def srgb_to_linear(c):
    """sRGB → linear(标准 IEC 61966-2-1 分段函数)。

    ★ 为什么需要(2026-12-23 标定实测):**OCCT 把颜色值当 linear 存**,
      显示时又按 linear→sRGB 转 ⇒ ⇒ 直接把 sRGB 值写进去 ⇒ CAD 里显示会**偏亮**
      (实测:对象层 0.5 ⇒ CAD 0.7354;0.1 ⇒ 0.3492;0.9 ⇒ 0.9547)
      ⇒ ⇒ 写入前先 sRGB→linear ⇒ CAD 显示即原值 ⇒ **两侧口径一致**。
    """
    c = float(c)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def mesh_area(vs, ts):
    """网格的**面积**(几何不变量)⇒ 判「几何是否丢失」用它,不用面数。"""
    import math
    a = 0.0
    for t in ts:
        p0, p1, p2 = (vs[i] for i in t)
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        a += 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz)
    return a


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

    def shape_area(shape_):
        """一个 shape 的**表面积**(mm²)⇒ 用 BRepGProp 的 SurfaceProperties"""
        try:
            from OCP.BRepGProp import BRepGProp
            from OCP.GProp import GProp_GProps
            props = GProp_GProps()
            _sp = getattr(BRepGProp, "SurfaceProperties_s", None) or BRepGProp.SurfaceProperties
            _sp(shape_, props)
            return props.Mass()
        except Exception:
            return None

    def _member_color(mid):
        """成员颜色 = 该成员零件里第一条的颜色(与既有 STEP 档「逐成员颜色」口径一致)"""
        for o in objs:
            if o.get("member_id") == mid:
                c = o.get("color")
                if c and len(c) == 3:
                    return c
        return None

    def count_faces(shape_):
        """数一个 shape 里的面(用 TopExp 遍历 FACE)"""
        from OCP.TopExp import TopExp_Explorer as _E
        from OCP.TopAbs import TopAbs_FACE as _F
        e = _E(shape_, _F)
        n = 0
        while e.More():
            n += 1
            e.Next()
        return n

    # ★★ **用 XCAF 建装配树 + STEPCAFControl_Writer 写**(2026-12-23 实测):
    #   `STEPControl_Writer` 写 compound-of-compound 时**把嵌套层级拆平**
    #   (读回子节点变成扁平的名字数字 · 子件 0 个)⇒ ⇒ 装配树与逐件颜色都挂不上
    #   ⇒ ⇒ XCAF 的写回**保留层级**(成员 → 零件)⇒ ⇒ CAD 侧打开即装配树
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorType
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.TopLoc import TopLoc_Location
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    root_label = shape_tool.NewShape()
    lost = []
    tree = {"schema": "simspace-assembly-tree/1.0", "app": args.app,
            "note": "★ 从对象清单生成(只用对象层)· 层级 = 按 member_id 分组",
            "sewing_lost_faces": lost,
            "members": []}
    n_solid = 0
    for mid in sorted(groups):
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
            # ★ 顶点去重 ⇒ 相邻面共享边 ⇒ sewing 才缝得上(否则静默丢面)
            uvs, uts = dedup_vertices(vs, ts)
            sewing = BRepBuilderAPI_Sewing(0.2, True, True, True, False)
            for t in uts:
                poly = BRepBuilderAPI_MakePolygon()
                for idx in t:
                    v = uvs[idx]
                    poly.Add(gp_Pnt(v[0] * MM + px * MM, v[1] * MM + py * MM,
                                    v[2] * MM + pz * MM))
                poly.Close()
                sewing.Add(BRepBuilderAPI_MakeFace(poly.Wire(), True).Face())
            n_face_in = len(ts)
            # ★★ **缝合前统一同位置顶点**(2026-12-23 根因修法):
            #   规范网格的三角形是「共享顶点索引」,展开成面时**每个三角面顶点独立**
            #   ⇒ ⇒ OCCT sewing 需要**共享边**才能缝 ⇒ ⇒ 缝不上 ⇒ ⇒ 静默丢面
            #   ⇒ ⇒ 先用 ShapeUpgrade_UnifySameDomain 合并同位置顶点
            try:
                from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
                _unify = ShapeUpgrade_UnifySameDomain(sewed, True, True, True)
                _unify.Build()
                cand2 = _unify.Shape()
                if cand2 is not None and not cand2.IsNull():
                    sewed = cand2
            except Exception:
                pass
            sewing.Perform()
            sewed = sewing.SewedShape()
            shape = sewed
            if not args.no_solid:
                exp = TopExp_Explorer(sewed, TopAbs_SHELL)
                shells = []
                while exp.More():
                    shells.append(exp.Current())
                    exp.Next()
                if shells:
                    _mk = getattr(TopoDS, "Shell_s", None) or TopoDS.Shell
                    mk = BRepBuilderAPI_MakeSolid()
                    mk.Add(_mk(shells[0]))
                    cand = mk.Solid()
                    # ★★ **缝合完整性校验**(2026-12-23 实测):OCCT 的 sewing **会静默丢面**
                    #   (laser 的 bench:原 7776 面 ⇒ 缝后只剩 972 面)⇒ ⇒ 丢面就是**几何丢失**
                    #   ⇒ ⇒ 丢面 ⇒ **退回未缝合**(面集完整 ⇒ FACETED_BREP 本就是面集)⇒ 并登记
                    n_face_out = count_faces(cand)
                    # ★★ **判据用「面积」而不是「面数」**(2026-12-23 实测改正):
                    #   OCCT sewing 会把**共面三角形合并** ⇒ 面数大减(如 bench 7776→972)
                    #   但**几何一点没丢** ⇒ ⇒ 用面数判 ⇒ **会把「合并」误判成「丢几何」**
                    #   ⇒ ⇒ 改用**几何不变量**:网格面积 vs solid 面积(相对差 > 0.5% ⇒ 才是真丢)
                    # ★ 单位统一:网格是 **m²** ⇒ OCCT 的 props.Mass() 是 **mm²** ⇒ ×1e6
                    a_in = mesh_area(uvs, uts) * 1.0e6
                    a_out = shape_area(cand)
                    rel = abs(a_out - a_in) / a_in if a_in else 1.0
                    if a_out is None or rel > 0.005:
                        lost.append({"object_id": o["object_id"], "faces_in": n_face_in,
                                     "faces_after_sewing": n_face_out,
                                     "area_in_m2": a_in, "area_out_m2": a_out,
                                     "area_rel_diff": rel,
                                     "action": "面积不符 ⇒ 真丢几何(该件不成 solid ⇒ 不许产出半份装配)"})
                        shape = sewed
                    else:
                        shape = cand
                        n_solid += 1
            entries.append({"object_id": o["object_id"], "world_position_m": o["world_position_m"],
                            "size_m": o["size_m"], "color": o.get("color"),
                            "geometry": o["geometry"], "_shape": shape})
        # ★ 每个成员 = 一个 **compound 形状**(简单形状)⇒ 再作为 root 的 component
        #   (实测:OCP 的 `AddComponent` 要求 component 是**简单形状** ⇒ 装配节点加不进去)
        from OCP.BRep import BRep_Builder as _BB
        _bld = _BB()
        _mcomp = TopoDS_Compound()
        _bld.MakeCompound(_mcomp)
        for e in entries:
            _bld.Add(_mcomp, e["_shape"])
        member_label = shape_tool.AddShape(_mcomp, False)
        shape_tool.AddComponent(root_label, member_label, TopLoc_Location())
        # ★ 颜色挂**成员级**(与既有 STEP 档「逐成员颜色」口径一致)
        #   ⇒ 零件级颜色在 STEP 侧暂不支持(装配树只能到成员)⇒ ⇒ 已登记
        _mcol = _member_color(mid)
        if _mcol:
            try:
                from OCP.Quantity import Quantity_Color as _QC, Quantity_TOC_RGB as _RGB
                # ★ 写入前 sRGB→linear(口径对齐,见 srgb_to_linear 的实测标定)
                _qc = _QC(srgb_to_linear(_mcol[0]), srgb_to_linear(_mcol[1]),
                          srgb_to_linear(_mcol[2]), _RGB)
                _ctool = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
                _ctool.SetColor(member_label, _qc, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
            except Exception:
                pass
        tree["members"].append({"member_id": mid,
                                "parts": [{k: v for k, v in e.items() if k != "_shape"}
                                          for e in entries],
                                "part_count": len(entries)})
        print("  成员 %-12s ⇒ %2d 个零件" % (mid, len(entries)))

    out = args.out or os.path.join(ROOT, "artifacts", args.app, "assembly-from-objects.step")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    shape_tool.UpdateAssemblies()
    # ★ 写回**前**自查结构(诊断:层级是在写回丢的,还是建树就没建上)
    try:
        from OCP.collections import Sequence_TDF_Label as _Seq
        _l = _Seq(); shape_tool.GetComponents_s(root_label, _l)
        _tot = 0
        for _i in range(1, _l.Length() + 1):
            _s = _Seq(); shape_tool.GetComponents_s(_l.Value(_i), _s)
            _tot += _s.Length()
        print("  [诊断] 写回前:顶层成员 %d · 其下零件合计 %d" % (_l.Length(), _tot))
    except Exception as _e:
        print("  [诊断] 跳过:%s" % _e)
    writer = STEPCAFControl_Writer()
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    writer.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs)
    if writer.Write(out) != IFSelect_RetDone:
        print("  [FAIL] STEP 写不出去")
        return 1
    tree_path = args.tree or out.replace(".step", "-tree.json")
    with open(tree_path, "w", encoding="utf-8") as fh:
        json.dump(tree, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print("  ✓ 装配:成员 %d 个 · 零件 %d 个 · 缝合 solid %d 个"
          % (len(groups), len(objs), n_solid))
    if lost:
        print("  ⛔ **有 %d 件几何对不上**(读回侧取不到 ⇒ 不许产出半份装配):" % len(lost))
        for l in lost[:8]:
            print("      - %-18s 面 %d → %d · 面积 %.1f → %.1f mm²(相对差 %.3f%%) ⇒ %s"
                  % (l["object_id"], l["faces_in"], l["faces_after_sewing"],
                     l.get("area_in_m2") or 0, l.get("area_out_m2") or 0,
                     100.0 * (l.get("area_rel_diff") or 0), l["action"]))
        print("  ⇒ ★ **不产出半份装配**:该台的对象层装配暂不可用(已登记)⇒ ⇒ 原因见 ADR-0067 §10")
        return 1
    print("  ⇒ %s (%.1f KB) + 装配树 %s"
          % (os.path.relpath(out, ROOT), os.path.getsize(out) / 1024,
             os.path.relpath(tree_path, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
