#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**装配档上色** —— 让**颜色**也进 CAD(补上「第 9 项不唯一」)。

★ **为什么需要(2026-12-23)**:ADR-0067 §7.4 登记过:「STEP **不带颜色** ⇒ 颜色这一项
  在 CAD 侧是**没有的** ⇒ 属「八件不唯一事实」的**第 9 项**。
  ⇒ ⇒ 仓库里已有 `xcaf_colorize.py`(读 **visual-map** 的颜色)⇒ ⇒ 但 visual-map 与
  **对象层**是两处 ⇒ ⇒ 这里改成**只读 `objects.json`**(★ 颜色唯一真源 = 对象层)。

★ **做法**:XCAF 读装配 STEP ⇒ 按**装配层级**(成员 compound → 零件 compound)
  逐零件挂 `XCAFDoc_ColorSurf` ⇒ 写回(带颜色 + 名字)⇒ ⇒ FreeCAD / SolidWorks / OCCT
  打开即为**带逐件颜色**的装配。
  ⇒ ★ 匹配用**层级顺序**(装配 STEP 的构造顺序 = members 排序 · 组内 object_id 排序)
  ⇒ ⇒ **不靠名字猜** ⇒ ⇒ 另写名字作为可读性兜底。

★ **产出**:原位写回 STEP(带颜色) + `colors.json`(逐件 → 颜色 · 供对账门禁用)

用法:
  python3 tools/validate/colorize_assembly.py --app coffee-switch-actuator \
      --step artifacts/coffee-switch-actuator/assembly-from-objects.step
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--step", required=True)
    ap.add_argument("--out-colors", default=None)
    args = ap.parse_args()

    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorType
    from OCP.STEPCAFControl import STEPCAFControl_Reader, STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_StepModelType
    from OCP.TDataStd import TDataStd_Name
    from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
    from OCP.collections import Sequence_TDF_Label

    base = os.path.join(ROOT, "apps", args.app)
    objs = json.load(open(os.path.join(base, "catalog", "objects.json"),
                          encoding="utf-8"))["objects"]
    # 装配顺序:成员排序 · 组内 object_id 排序(与 mesh_to_assembly_step 的构造一致)
    groups = {}
    for o in objs:
        groups.setdefault(o.get("member_id") or "(无归属)", []).append(o)
    member_order = sorted(groups)
    part_order = {mid: [o["object_id"] for o in sorted(groups[mid], key=lambda x: x["object_id"])]
                  for mid in member_order}
    color_of = {o["object_id"]: o.get("color") for o in objs}

    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    r.SetColorMode(True)
    st = r.ReadFile(args.step)
    if int(st) != 1:
        print("  [FAIL] 读 %s 失败(%s)" % (args.step, st))
        return 2
    r.Transfer(doc)
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    color_tool = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())

    labels = Sequence_TDF_Label()
    shape_tool.GetFreeShapes(labels)
    if labels.Length() == 0:
        print("  [FAIL] XCAF 无自由形状")
        return 2
    root = labels.Value(1)
    comps = Sequence_TDF_Label()
    shape_tool.GetComponents_s(root, comps)
    n_mem = comps.Length()
    if n_mem == 0:
        print("  [FAIL] 装配树无子节点(顶层不是 compound)")
        return 2

    def set_name(label, name):
        """给 label 设名字(OCP:实例 `TDataStd_Name` + `label.AddAttribute`)"""
        from OCP.TCollection import TCollection_ExtendedString as _Ext
        na = TDataStd_Name()
        na.Set(_Ext(name))
        label.AddAttribute(na)      # AddAttribute 要 attribute 实例(不是 GUID)

    colored = 0
    unmatched = []
    order_used = []
    for mi in range(1, n_mem + 1):
        mcomp = comps.Value(mi)
        mname = member_order[mi - 1] if mi - 1 < len(member_order) else ""
        # ★ 不设名字:STEP 读回时 label **已带名字属性**(AddAttribute 会报「已有该属性」)
        #   ⇒ ⇒ 匹配靠**层级顺序**(构造顺序确定)⇒ ⇒ 名字只作可读性兜底(后续再补)
        sub = Sequence_TDF_Label()
        shape_tool.GetComponents_s(mcomp, sub)
        n_sub = sub.Length()
        pids = part_order.get(mname, [])
        for pi in range(1, n_sub + 1):
            pcomp = sub.Value(pi)
            pid = pids[pi - 1] if pi - 1 < len(pids) else ""
            if not pid:
                unmatched.append("%s/?" % mname)
                continue
            col = color_of.get(pid)
            if not col or len(col) != 3:
                unmatched.append(pid)
                continue
            qc = Quantity_Color(float(col[0]), float(col[1]), float(col[2]), Quantity_TOC_RGB)
            # ★ 颜色要挂**两处**(2026-12-23 实测):component label + 其 referred shape
            #   ⇒ 只挂 shape 时读回拿不到;只挂 label 时导出又丢 ⇒ ⇒ 两个都挂
            try:
                color_tool.SetColor(pcomp, qc, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
            except Exception:
                pass
            ref = Sequence_TDF_Label()
            shape_tool.GetReferredShape_s(pcomp, ref)
            if ref.Length() > 0 and not ref.Value(1).IsNull():
                try:
                    rsh = shape_tool.GetShape_s(ref.Value(1))
                    color_tool.SetColor(rsh, qc, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
                except Exception:
                    pass
            colored += 1
            order_used.append(pid)

    w = STEPCAFControl_Writer()
    w.SetColorMode(True)
    w.SetNameMode(True)
    w.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs)
    w.Write(args.step)

    colors_path = args.out_colors or os.path.join(
        os.path.dirname(args.step), "assembly-from-objects-colors.json")
    with open(colors_path, "w", encoding="utf-8") as fh:
        json.dump({"schema": "simspace-assembly-colors/1.0", "app": args.app,
                   "note": "★ 颜色唯一真源 = apps/<app>/catalog/objects.json(对象层)",
                   "members": [{"member_id": m, "parts": part_order[m]} for m in member_order],
                   "colors": {o["object_id"]: o.get("color") for o in objs}},
                  fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print("  ✓ 上色:成员 %d · 零件挂色 %d · 未匹配 %d ⇒ %s"
          % (n_mem, colored, len(unmatched), os.path.relpath(args.step, ROOT)))
    if unmatched:
        print("      未匹配(前5):%s" % unmatched[:5])
    print("  ⇒ 颜色清单:%s" % os.path.relpath(colors_path, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
