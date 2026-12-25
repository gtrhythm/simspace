#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**精确档 v2(丙路线)** —— 从**对象层**派生**解析 B-rep**装配 STEP。

★ **为什么做(2026-12-24,ADR-0068 决策 3「丙」)**:
  现有 `assembly-exact.step` 是「**第二模型**」—— 它按 **csg-tree 的成员包络**走:
  · 覆盖 5/30 零件(11 个成员根本没进)
  · 粒度是**成员**而非**零件**
  · 位置把「相对父的局部 `offset_m`」当世界位置(根成员 `placement=null` ⇒ 差 150~197 mm)
  ⇒ ⇒ 同机位核对:**像素差 73.68%** ⇒ ⇒ 不满足「所有展示都是同一个模型映射到的结果」。

★ **本脚本的做法(同源)**:
  ① 输入**只有** `apps/<app>/catalog/objects.json`(零件清单 · 世界位置 · 颜色 · 尺寸)
  ② 逐件读它的**规范几何基准**里的 `provenance.generation.tree`(声明式特征树)
  ③ 用 OCCT **重建解析 B-rep**(真圆柱面 / 真圆角面 / 真孔)
  ④ 位置取**对象层的 `world_position_m`**(与渲染器同口径)
  ⑤ 装配树**按 `member_id` 分组**(与对象层同构)⇒ ⇒ XCAF 写回 STEP
  ⇒ ⇒ ⇒ 结果:**同源 + 零件级 + 全覆盖** ⇒ ⇒ 「五档 CAD」收敛到**一个模型**。

★ **不做的事(诚实边界)**:
  · 不支持的特征树 op ⇒ **跳过该件并登记**(不静默、不造假)
  · 螺纹(`threaded_rod`)⇒ 重建**核心圆柱**(螺纹沟槽不解析)⇒ **登记**
  · `made_source`(真源派生件)⇒ 用**包围盒**重建 ⇒ **登记**(其真源可能是 STL/DXF 外廓)

用法:
  python3 tools/validate/mesh_to_exact_step.py --app coffee-switch-actuator
"""
import argparse
import json
import math
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")


# ---------------------------------------------------------------- 参数解算
def resolve(node, size, part_sizes=None, _fapprox=None):
    if _fapprox is None:
        _fapprox = []
    """解算特征树里的参数引用:`{"$": "size[0]"}` / `{"$": "size:min"}` / `{"$": "size:max"}` / 数字。"""
    if isinstance(node, (int, float)):
        return float(node)
    if isinstance(node, dict):
        # ★ 比例形式:`{"ratio": 0.45, "ratio_of": {"$": "size:max"}}`
        if "ratio" in node and "ratio_of" in node:
            return float(node["ratio"]) * float(resolve(node["ratio_of"], size, part_sizes, _fapprox))
        # ★ **跨件尺寸引用**:`{"$part": "x_screw", "size_index": 1}` ⇒ 取那个件的尺寸
        #   (必须在 `ref is None → return node` **之前**判 ⇒ 否则原样返回 dict ⇒ float() 报错)
        if "$part" in node:
            pid = node["$part"]
            idx = int(node.get("size_index", 0))
            ps = (part_sizes or {}).get(pid)
            if ps is None:
                # ★ 降级:引用件取不到 ⇒ 用**本件**尺寸的同轴 ⇒ **登记为近似**
                #   (不静默:note 里写明「跨件引用降级」)
                _f = float(size[idx]) if idx < len(size) else float(max(size))
                _fapprox.append((pid, idx, _f))
                return _f
            return float(ps[idx])
        ref = node.get("$")
        if ref is None:
            return node
        if ref.startswith("size["):
            return float(size[int(ref[5:-1])])
        if ref == "size:min":
            return float(min(size))
        if ref == "size:max":
            return float(max(size))
        raise ValueError("未支持的参数引用:%r" % ref)
    if isinstance(node, list):
        return [resolve(x, size) for x in node]
    return node


def mesh_size(mesh):
    """★ 尺寸取**网格包围盒**(与 ADR-0067「尺寸从包围盒算」一致 ⇒ 与对象层同源)。"""
    vs = mesh["vertices"]
    lo = [min(v[i] for v in vs) for i in range(3)]
    hi = [max(v[i] for v in vs) for i in range(3)]
    return [hi[i] - lo[i] for i in range(3)], lo, hi


# ---------------------------------------------------------------- 解析重建
# ★ **有损边的结构化标签**(2026-12-24):「描述 → 解析表示」这条边上**丢了什么**
#   ⇒ 与 tools/validate/information-loss.registry.json 一一对应 ⇒ 门禁核对 ⇒ **不许静默**
OP_LOSS = {
    "rounded_box": [],          # 圆角盒 ⇒ 真圆角面 ⇒ 无损
    "cylinder": [],             # 圆柱 ⇒ 真圆柱面 ⇒ 无损
    "washer": [],               # 带孔件 ⇒ 真布尔孔 ⇒ 无损
    "extrude_rail": [],         # 矩形截面 ⇒ 真长方体 ⇒ 无损
    "threaded_rod": ["thread_groove_not_analytic"],
    "fan": ["complex_feature_bbox_standin"],
    "frame": ["complex_feature_bbox_standin"],
    "bench": ["complex_feature_bbox_standin"],
    "bed_shell": ["complex_feature_bbox_standin"],
    "made_source": ["source_derived_bbox_standin"],
    "shell": ["shell_vs_solid_envelope_semantics"],
}


def build_shape(op, tree, size, radius_default=0.002, segments=64, part_sizes=None, _fapprox=None):
    if _fapprox is None:
        _fapprox = []
    """按 op 重建**解析 B-rep**(件中心为原点)⇒ 返回 (shape, note) 或 (None, 跳过原因)。"""
    from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder,
                                 BRepPrimAPI_MakePrism)
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.gp import gp_Pnt, gp_Ax2, gp_Dir, gp_Vec

    if op == "rounded_box":
        half = [size[0] / 2.0, size[1] / 2.0, size[2] / 2.0]
        r = min(float(tree.get("radius", radius_default)), min(half) * 0.95)
        box = BRepPrimAPI_MakeBox(gp_Pnt(-half[0], -half[1], -half[2]),
                                  half[0] * 2, half[1] * 2, half[2] * 2).Shape()
        if r > 1e-9:
            from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
            from OCP.TopExp import TopExp_Explorer
            from OCP.TopAbs import TopAbs_EDGE
            from OCP.TopoDS import TopoDS
            # ★ OCCT 的 MakeFillet.Add 收的是**边**(不是面)⇒ 盒的 12 条棱全加圆角
            mf = BRepFilletAPI_MakeFillet(box)
            n_seg = int(tree.get("segments", 4))
            exp = TopExp_Explorer(box, TopAbs_EDGE)
            n_edge = 0
            while exp.More():
                mf.Add(r, TopoDS.Edge(exp.Current()))
                n_edge += 1
                exp.Next()
            try:
                box = mf.Shape()
            except Exception as e:
                return box, "圆角盒(圆角 %d 段失败⇒退化为尖角:%s)" % (n_seg, e)
            return box, "圆角盒(半径 %.2f mm · %d 条棱)" % (r * 1000, n_edge)
        return box, "盒(半径为 0)"

    if op == "cylinder":
        d = float(resolve(tree["diameter"], size))
        L = float(resolve(tree["length"], size))
        axis = tree.get("axis", "z")
        shp = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)),
                                        d / 2.0, L).Shape()
        # ★ OCCT 的 MakeCylinder 是**从基点向上**建(z: 0→L)⇒ 质心在 L/2
        #   ⇒ 网格是**居中**的 ⇒ ⇒ 先沿轴平移 −L/2 居中,再转轴
        shp = _center_axis(shp, L)
        return _rotate_axis(shp, axis), "圆柱(轴 %s · ∅%.1f × %.1f mm)" % (axis, d * 1000, L * 1000)

    if op == "washer":
        od = float(resolve(tree["od"], size))
        idm = float(resolve(tree["id"], size))
        h = float(resolve(tree["h"], size))
        axis = tree.get("axis", "z")
        outer = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), od / 2.0, h).Shape()
        inner = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), idm / 2.0, h * 1.2).Shape()
        cut = BRepAlgoAPI_Cut(outer, inner).Shape()
        cut = _center_axis(cut, h)
        return _rotate_axis(cut, axis), "带孔件(外径 %.1f · 孔径 %.1f · 高 %.1f mm)" % (od * 1000, idm * 1000, h * 1000)

    if op == "extrude_rail":
        axis = tree.get("axis", "z")
        li = int(tree.get("length_i", 2))
        L = size[li]
        if "cross_i" in tree:
            i0, i1 = tree["cross_i"]
            cw, ch = size[i0], size[i1]
        else:
            cw = ch = max(size[i] for i in range(3) if i != li)
        # 矩形截面 ⇒ 长方体(旋转到目标轴)
        hx, hy, hz = cw / 2.0, ch / 2.0, L / 2.0
        if axis == "x":
            hx, hz = L / 2.0, cw / 2.0
            hy = ch / 2.0
        elif axis == "y":
            hy = L / 2.0
            hx = cw / 2.0
            hz = ch / 2.0
        else:
            hz = L / 2.0
        box = BRepPrimAPI_MakeBox(gp_Pnt(-hx, -hy, -hz), hx * 2, hy * 2, hz * 2).Shape()
        return box, "矩形导轨/带条(截面 %.1f×%.1f mm · 长 %.0f mm · 轴 %s)" % (
            cw * 1000, ch * 1000, L * 1000, axis)

    if op == "threaded_rod":
        d = float(resolve(tree["diameter"], size))
        L = float(resolve(tree["length"], size))
        axis = tree.get("axis", "z")
        core_r = d / 2.0 / 1.18
        shp = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), core_r, L).Shape()
        shp = _center_axis(shp, L)
        return _rotate_axis(shp, axis), ("丝杠(轴 %s · 核心 ⌀%.2f mm)· ★ **螺纹沟槽未解析**"
                                         "(核心圆柱 + 登记)" % (axis, core_r * 2000))

    if op == "shell":
        # 薄壳件(容器/外壳):**外盒 − 内盒** ⇒ 真壁厚(不是实心盒)
        wall = float(tree.get("wall", 0.003))
        half = [x / 2.0 for x in size]
        outer = BRepPrimAPI_MakeBox(gp_Pnt(-half[0], -half[1], -half[2]),
                                   half[0] * 2, half[1] * 2, half[2] * 2).Shape()
        iw = [max(1e-4, half[i] - wall) for i in range(3)]
        inner = BRepPrimAPI_MakeBox(gp_Pnt(-iw[0], -iw[1], -iw[2]),
                                   iw[0] * 2, iw[1] * 2, iw[2] * 2).Shape()
        cut = BRepAlgoAPI_Cut(outer, inner).Shape()
        return cut, "薄壳(壁厚 %.1f mm)" % (wall * 1000)

    if op in ("bench", "bed_shell", "fan", "frame"):
        # ★ 这些是**多实体/带腿/带叶片**的复杂件 ⇒ 解析重建成本高 ⇒
        #   本轮用**包围盒盒**代替(与网格外包一致)⇒ **明确登记**(不是悄悄近似)
        half = [x / 2.0 for x in size]
        box = BRepPrimAPI_MakeBox(gp_Pnt(-half[0], -half[1], -half[2]),
                                  half[0] * 2, half[1] * 2, half[2] * 2).Shape()
        return box, "%s ⇒ **包围盒盒**(复杂多实体件·解析重建待做·已登记)" % op

    if op == "made_source":
        # 真源派生件(STL 包围盒 / DXF 外廓)⇒ 用包围盒重建
        half = [s / 2.0 for s in size]
        box = BRepPrimAPI_MakeBox(gp_Pnt(-half[0], -half[1], -half[2]),
                                  half[0] * 2, half[1] * 2, half[2] * 2).Shape()
        return box, "真源派生件 ⇒ **包围盒**(原为真源派生·此处登记)"

    return None, "op=%r 未支持解析重建 ⇒ 跳过(登记)" % op


def _center_axis(shape, length):
    """把「从基点向上建」的轴对称体沿 −z 平移 L/2 ⇒ 居中(与网格 bbox 口径一致)。"""
    from OCP.gp import gp_Trsf, gp_Vec
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(0.0, 0.0, -length / 2.0))
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def _rotate_axis(shape, axis):
    from OCP.gp import gp_Trsf, gp_Ax1, gp_Pnt, gp_Dir
    if axis == "z":
        return shape
    trsf = gp_Trsf()
    if axis == "x":
        trsf.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0)), math.pi / 2)
    else:
        trsf.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)), math.pi / 2)
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--include-reference", action="store_true",
                    help="★ 连 role=reference 的**参照体**(人手 wearer_*)也进精确档 ⇒ "
                         "默认**不进**(精确档 = 制造级 CAD ⇒ 参照体不是产品件)")
    args = ap.parse_args()
    base = os.path.join(ROOT, "apps", args.app)
    objs = json.load(open(os.path.join(base, "catalog", "objects.json"), encoding="utf-8"))["objects"]
    if not args.include_reference:
        n0 = len(objs)
        objs = [o for o in objs if o.get("role") != "reference"]
        if n0 != len(objs):
            print("  · 精确档排除 %d 件 role=reference 的参照体(不是产品件)" % (n0 - len(objs)))

    from OCP.gp import gp_Pnt, gp_Ax2, gp_Dir, gp_Vec, gp_Trsf
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorType
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_StepModelType
    from OCP.TopLoc import TopLoc_Location
    from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB

    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    color_tool = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    root_label = shape_tool.NewShape()

    groups = {}
    for o in objs:
        groups.setdefault(o.get("member_id") or "(无归属)", []).append(o)

    # ★ 跨件尺寸引用需要**全部件的尺寸**
    part_sizes = {}
    for o in objs:
        gp_ = o["geometry"]
        mp_ = os.path.join(base, gp_) if not os.path.isabs(gp_) else gp_
        if os.path.exists(mp_):
            try:
                _m = json.load(open(mp_, encoding="utf-8"))
                _s, _lo, _hi = mesh_size(_m)
                part_sizes[o["object_id"]] = _s
            except Exception:
                pass

    built = 0
    skipped = []
    losses = {}
    notes = {}
    member_order = sorted(groups)
    for mid in member_order:
        entries = []
        for o in sorted(groups[mid], key=lambda x: x["object_id"]):
            oid = o["object_id"]
            gpath = o["geometry"]
            mp = os.path.join(base, gpath) if not os.path.isabs(gpath) else gpath
            if not os.path.exists(mp):
                skipped.append({"object_id": oid, "reason": "几何基准文件不存在"})
                continue
            mesh = json.load(open(mp, encoding="utf-8"))
            tree = ((mesh.get("provenance") or {}).get("generation") or {}).get("tree")
            if not tree:
                skipped.append({"object_id": oid, "reason": "无特征树(非声明式生成)"})
                continue
            size, _lo, _hi = mesh_size(mesh)
            op = tree.get("op")
            _fapprox = []
            try:
                shape, note = build_shape(op, tree, size, part_sizes=part_sizes,
                                          _fapprox=_fapprox)
                if _fapprox:
                    note += " · ⚠ 跨件尺寸引用降级为本件尺寸(%s)" % ",".join(
                        "%s[%d]=%.1fmm" % (a, b, c * 1000) for a, b, c in _fapprox)
            except Exception as e:
                skipped.append({"object_id": oid, "reason": "重建失败:%s" % e})
                continue
            if shape is None:
                skipped.append({"object_id": oid, "reason": note})
                continue
            # 放到**对象层的世界位置**(唯一真源)
            # ★★ **单位换算(2026-12-24 修正)**:OCCT 的内部长度单位默认是**毫米**
            #   ⇒ 写 STEP 时 `write.step.unit=MM` ⇒ **不会**自动把米换算成毫米
            #   ⇒ 直接把「米」写进去 ⇒ 读回按毫米 ⇒ **差 1000 倍**
            #   (实测:读回 world_center_mm = 0.025 / 0.2725 / 0.0465,而应是 25 / 272.5 / 46.5)
            #   ⇒ ⇒ 写前 **米 → 毫米(×1000)** ⇒ ★ 与其它档的 STEP 口径一致
            trsf = gp_Trsf()
            trsf.SetTranslation(gp_Vec(*[float(x) * 1000.0 for x in o["world_position_m"]]))
            # 形状本身也按米建 ⇒ 整体放大到毫米
            _sc = gp_Trsf()
            _sc.SetScale(gp_Pnt(0, 0, 0), 1000.0)
            shape = BRepBuilderAPI_Transform(shape, _sc, True).Shape()
            shape = BRepBuilderAPI_Transform(shape, trsf, True).Shape()
            lab = shape_tool.AddShape(shape, False)
            col = o.get("color")
            if col and len(col) == 3:
                try:
                    color_tool.SetColor(lab, Quantity_Color(float(col[0]), float(col[1]),
                                                             float(col[2]), Quantity_TOC_RGB),
                                        XCAFDoc_ColorType.XCAFDoc_ColorSurf)
                except Exception:
                    pass
            entries.append((oid, lab, note))
            built += 1
            notes[oid] = note
            _loss = list(OP_LOSS.get(op, ["unregistered_op_loss"]))
            if _fapprox:
                _loss.append("cross_part_ref_degraded")
            losses[oid] = {"op": op, "losses": _loss}
        if not entries:
            continue
        member_label = shape_tool.NewShape()
        for _oid, lab, _n in entries:
            shape_tool.AddComponent(member_label, lab, TopLoc_Location())
        shape_tool.AddComponent(root_label, member_label, TopLoc_Location())

    out = args.out or os.path.join(ROOT, "artifacts", args.app, "assembly-exact-v2.step")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    from OCP.Interface import Interface_Static
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    shape_tool.UpdateAssemblies()
    w = STEPCAFControl_Writer()
    w.SetNameMode(True)
    w.SetColorMode(True)
    w.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs)
    if w.Write(out) != 1:
        print("  [FAIL] STEP 写不出去")
        return 1
    rep = {"schema": "simspace-exact-v2/1.0", "app": args.app,
           "built": built, "skipped": len(skipped), "skipped_detail": skipped,
           "members": len(member_order), "file": os.path.relpath(out, ROOT),
           "losses": losses,
           "loss_registry": "tools/validate/information-loss.registry.json",
           "note": "★ 丙路线:逐件从**特征树**重建解析 B-rep · 位置取对象层 world_position_m"}
    with open(os.path.join(ROOT, "artifacts", args.app, "assembly-exact-v2.report.json"),
              "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print("  ✓ 精确档 v2:重建 %d 件 · 跳过 %d 件 · 成员 %d ⇒ %s"
          % (built, len(skipped), len(member_order), os.path.relpath(out, ROOT)))
    for s in skipped[:6]:
        print("      · 跳过 %s:%s" % (s["object_id"], s["reason"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
