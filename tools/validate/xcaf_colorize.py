#!/usr/bin/env python3
"""P10-A · XCAF 装配颜色后处理器。

读取 mesh-export 生成的 assembly.step(STEPCAFControl_Reader 解析装配树,
已实证子节点数正确) ⇒ 逐成员按 visual-map 颜色挂 XCAF SurfaceColor ⇒
STEPCAFControl_Writer 写回 ⇒ FreeCAD/OCCT 打开即为:装配树 + 逐件颜色。

用法: python3 xcaf_colorize.py <space.json> <map.json> <assembly.step>
只读真源(space/map);产物为原位写回(仅 style 层,不改几何)。
"""
import json
import sys
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorType
from OCP.STEPCAFControl import STEPCAFControl_Reader, STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_StepModelType
from OCP.TDataStd import TDataStd_Name
from OCP.Quantity import Quantity_Color, Quantity_ColorRGBA
from OCP.Quantity import Quantity_TOC_RGB
from OCP.collections import Sequence_TDF_Label
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box


def main():
    space_path, map_path, step_path = sys.argv[1], sys.argv[2], sys.argv[3]
    # 真源:visual-map(逐成员颜色) + space(成员清单)
    vmap = json.load(open(map_path))
    # 可选:同目录 csg-tree.json(assembly 成员的 color_rgb 口径)
    tree_colors = {}
    import os
    tree_path = os.path.join(os.path.dirname(step_path), "csg-tree.json")
    if os.path.exists(tree_path):
        try:
            tree = json.load(open(tree_path))
            for m in tree.get("members", []):
                mid = m.get("member_id")
                c = m.get("color_rgb")
                if mid and c and len(c) == 3:
                    tree_colors[mid] = tuple(float(x) for x in c)
        except Exception:
            pass
    # visual-map: members[] = [{member_id,…}];parts[] = [{part_id,member_id,color,…}]
    #   逐成员颜色 = 该成员 parts 里第一条 own 件的颜色(visual-binding-spec §2)
    color_of = {}
    for entry in vmap.get("members", []):
        if isinstance(entry, dict) and entry.get("member_id"):
            c = entry.get("color_rgb") or entry.get("color")
            if c and len(c) == 3:
                color_of[entry["member_id"]] = tuple(float(x) for x in c)
    for part in vmap.get("parts", []):
        mid = part.get("member_id")
        c = part.get("color")
        if mid and c and len(c) == 3 and mid not in color_of:
            color_of[mid] = tuple(float(x) for x in c)

    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True); r.SetColorMode(True)
    st = r.ReadFile(step_path)
    if int(st) != 1:
        print(f"ERROR:读 {step_path} 失败({st})"); sys.exit(2)
    r.Transfer(doc)
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    color_tool = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())

    labels = Sequence_TDF_Label()
    shape_tool.GetFreeShapes(labels)
    if labels.Length() == 0:
        print("ERROR:XCAF 无自由形状"); sys.exit(2)
    root = labels.Value(1)
    comps = Sequence_TDF_Label()
    shape_tool.GetComponents_s(root, comps)
    n = comps.Length()
    if n == 0:
        print("ERROR:XCAF 无装配子节点(装配树缺失)"); sys.exit(2)

    # 逐组件挂色:匹配 visual-map 颜色(名字或颜色 list 顺序 fallback)
    colored = 0
    unmatched = []
    for k in range(1, n + 1):
        comp = comps.Value(k)
        # 组件名(可能是 =>[...] 格式)→ 找 referred shape 的名字
        ref_lab = comp.__class__()
        shape_tool.GetReferredShape_s(comp, ref_lab)
        name = ""
        na = TDataStd_Name()
        target = ref_lab if not ref_lab.IsNull() else comp
        if target.FindAttribute(TDataStd_Name.GetID_s(), na):
            name = na.Get().ToExtString()
        col_rgb = color_of.get(name)
        if col_rgb is None:
            # CSG 叶子名(<member>.leaf<i> / <member>_leaf<i>)⇒ 前缀匹配回退
            for key in color_of:
                if name.startswith(key):
                    col_rgb = color_of[key]
                    break
        if col_rgb is None and tree_colors:
            # csg-tree.json 逐成员 color_rgb(与 STEP 同源的登记口径)
            for key, c in tree_colors.items():
                if name.startswith(key):
                    col_rgb = c
                    break
        if col_rgb is None:
            unmatched.append(name)
            continue
        qc = Quantity_Color(col_rgb[0], col_rgb[1], col_rgb[2], Quantity_TOC_RGB)
        shape = shape_tool.GetShape_s(comp)
        color_tool.SetColor(shape, qc, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
        colored += 1

    # 写回
    w = STEPCAFControl_Writer()
    w.SetColorMode(True); w.SetNameMode(True)
    w.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs)
    w.Write(step_path)
    print(f"xcaf_colorize:{step_path} · 组件 {n} · 挂色 {colored} · 未匹配 {len(unmatched)}")
    if unmatched:
        print(f"  未匹配名(前5):{unmatched[:5]}")
    if colored < n:
        sys.exit(3)


if __name__ == "__main__":
    main()
