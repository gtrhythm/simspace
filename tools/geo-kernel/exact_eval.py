#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""精确档求值器（OCCT）—— 几何函数接口的第二档。

> 思想(spec f-assembly-spec §10)：**同一棵特征树，多档求值器**；
>   · 体素档：SDF + Surface Nets（Rust 侧 geo-kernel，零第三方）
>   · 精确档：**解析 B-rep**（真圆柱面/平面/圆角面），本脚本用 OCCT 实现
>   **判据必须与档位解耦**：体积/包围盒/孔心孔径/壁厚/配合间隙的断言对两档都成立。

用法:
  python3 exact_eval.py --csg <csg.json> [--attrs <attrs.json>] [--out-step out.step]
                         [--out-stl out.stl] [--json report.json]

csg.json 的 schema 与 Rust 侧 parse_csg **完全一致**:
  {"prim":"box","size":[x,y,z],"center":[cx,cy,cz]}
  {"prim":"cylinder","diameter":D,"height":H,"center":[cx,cy,cz]}
  {"prim":"sphere","radius":R,"center":[...]}
  {"op":"union"|"subtract"|"intersect","a":<node>,"b":<node>}
  参数可用 {"$attr":"geom_size_x"} 引用(从 --attrs 提供的成员属性表解析)

单位:输入 mm(与 Rust 侧 polygonize 的输出单位一致),OCCT 内部按 mm 建模。
"""
import json
import sys


def load_node(node, attrs, depth=0):
    """返回 (shape, kind)。shape 为 OCCT TopoDS_Shape。"""
    from OCP.BRepPrimAPI import (
        BRepPrimAPI_MakeBox,
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakeSphere,
    )
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse, BRepAlgoAPI_Common
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform

    if depth > 32:
        raise ValueError("特征树过深(>32)")

    def num(v):
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, dict) and "$attr" in v:
            name = v["$attr"]
            if name not in attrs:
                raise ValueError(f"属性引用未解析: $attr={name} 不在属性表里")
            spec = attrs[name]
            val = spec.get("value") if isinstance(spec, dict) else spec
            dim = spec.get("dim", "m") if isinstance(spec, dict) else "m"
            x = float(val)
            # 米 ⇒ 毫米(与 Rust 侧同一口径:属性以米存,几何以毫米算)
            return x * 1000.0 if dim == "m" else x
        # $member / $variant(与内核 num_or_attr 同口径;P13-A 任务-30)
        if "$member" in v:
            members = attrs.get("_members")
            if members is None or v["$member"] not in members:
                raise ValueError(f"$member 引用未解析: {v['$member']}")
            return float(members[v["$member"]])
        if "$variant" in v:
            variants = attrs.get("_variant")
            if variants is None or v["$variant"] not in variants:
                raise ValueError(f"$variant 引用未解析: {v['$variant']}")
            return float(variants[v["$variant"]])
        raise ValueError(f"参数既不是数也不是 $attr/$member/$variant 引用: {v!r}")

    def vec(v, default=(0.0, 0.0, 0.0)):
        if v is None:
            return default
        return tuple(num(x) for x in v)

    if "op" in node:
        op = node["op"]
        a = load_node(node["a"], attrs, depth + 1)[0]
        b = load_node(node["b"], attrs, depth + 1)[0]
        if op == "union":
            return BRepAlgoAPI_Fuse(a, b).Shape(), "fuse"
        if op == "subtract":
            return BRepAlgoAPI_Cut(a, b).Shape(), "cut"
        if op == "intersect":
            return BRepAlgoAPI_Common(a, b).Shape(), "common"
        raise ValueError(f"未知运算: {op}")

    prim = node.get("prim")
    if prim == "box":
        size = vec(node.get("size"), (1.0, 1.0, 1.0))
        center = vec(node.get("center"))
        mk = BRepPrimAPI_MakeBox(gp_Pnt(*center), size[0], size[1], size[2])
        return mk.Shape(), "box"
    if prim == "cylinder":
        d = num(node["diameter"])
        h = num(node["height"])
        center = vec(node.get("center"))
        axis = gp_Ax2(gp_Pnt(*center), gp_Dir(0, 0, 1))
        mk = BRepPrimAPI_MakeCylinder(axis, d / 2.0, h)
        return mk.Shape(), "cylinder"
    if prim == "sphere":
        r = num(node["radius"])
        center = vec(node.get("center"))
        mk = BRepPrimAPI_MakeSphere(gp_Pnt(*center), r)
        return mk.Shape(), "sphere"
    raise ValueError(f"未知原语: {prim!r}(精确档目前支持 box/cylinder/sphere 与三种布尔)")


def main():
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--csg", required=True)
    ap.add_argument("--attrs")
    ap.add_argument("--out-step")
    ap.add_argument("--out-stl")
    ap.add_argument("--json")
    args = ap.parse_args()

    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    node = json.load(open(args.csg, encoding="utf-8"))
    attrs = {}
    if args.attrs:
        raw = json.load(open(args.attrs, encoding="utf-8"))
        attrs = raw.get("attrs", raw) if isinstance(raw, dict) else {}

    shape, kind = load_node(node, attrs)

    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    volume = props.Mass()

    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box, True)
    if box.IsVoid():
        # 空形状(布尔结果为空,如"配合件与孔有间隙 ⇒ 求交为空")——**这是有效结果**,不是错误
        xmin = ymin = zmin = xmax = ymax = zmax = 0.0
        empty = True
    else:
        xmin, ymin, zmin = box.CornerMin().X(), box.CornerMin().Y(), box.CornerMin().Z()
        xmax, ymax, zmax = box.CornerMax().X(), box.CornerMax().Y(), box.CornerMax().Z()
        empty = False

    # 解析面普查(P13-A · S8 判据数据源):圆柱面半径集/平面数/非解析面数
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_SurfaceType
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE
    cyl_radii = []
    plane_n = 0
    other_n = 0
    from OCP.TopoDS import TopoDS
    fexp = TopExp_Explorer(shape, TopAbs_FACE)
    while fexp.More():
        st = BRepAdaptor_Surface(TopoDS.Face(fexp.Current())).GetType()
        if st == GeomAbs_SurfaceType.GeomAbs_Cylinder:
            cyl_radii.append(round(BRepAdaptor_Surface(TopoDS.Face(fexp.Current())).Cylinder().Radius(), 6))
        elif st == GeomAbs_SurfaceType.GeomAbs_Plane:
            plane_n += 1
        else:
            other_n += 1
        fexp.Next()

    report = {
        "evaluator": "exact-brep/OCCT",
        "kind": kind,
        "volume_mm3": volume,
        "empty": empty,
        "bbox_mm": [xmin, ymin, zmin, xmax, ymax, zmax],
        "size_mm": [xmax - xmin, ymax - ymin, zmax - zmin],
        "tier": "exact-brep",
        "cylindrical_face_radii_mm": sorted(set(cyl_radii)),
        "cylindrical_face_count": len(cyl_radii),
        "plane_face_count": plane_n,
        "nonanalytic_face_count": other_n,
        "fully_analytic": other_n == 0,
    }

    if args.out_step:
        from OCP.STEPControl import STEPControl_Writer, STEPControl_StepModelType
        w = STEPControl_Writer()
        w.Transfer(shape, STEPControl_StepModelType.STEPControl_AsIs)
        w.Write(args.out_step)
        report["step"] = args.out_step
    if args.out_stl:
        from OCP.StlAPI import StlAPI_Writer
        from OCP.Interface import Interface_Static
        stl = StlAPI_Writer()
        stl.ASCIIMode = False
        stl.Write(shape, args.out_stl)
        report["stl"] = args.out_stl
    if args.json:
        json.dump(report, open(args.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(
        f"exact-brep: kind={kind} · 体积={volume:.6f} mm³ · "
        f"bbox={['%.3f' % v for v in report['size_mm']]} mm"
    )


if __name__ == "__main__":
    main()
