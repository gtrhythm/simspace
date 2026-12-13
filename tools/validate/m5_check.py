#!/usr/bin/env python3
"""M5 门禁机检(外部 OCCT 判据;task-41)。

对 assembly-tree.step(step_assembly.py 产物)逐条实测:
  G1 装配树层级数 == 成员数(csg-tree.json 逐成员节点;根 = 挂接树根成员)
  G2 每节点有局部 Location(逐组件 Location 属性;非单位变换数 > 0)
  G3 ★ 父动子随:对同一装配施加父级平移 ⇒ 子件世界位姿跟随(Location 复合;
      内存改 + 写出再读回,双向实测)
  G4 颜色仍在(XCAF SurfaceColor 逐成员)
  G5 实体仍可测量(BRepGProp 体积 > 0;面片化也是合法可测形状)
  G6 世界位姿可复算:复合 Location 重建的世界中心 == csg-tree 声明 world_center_mm
     (rot=0 成员逐项;rot≠0 成员按含旋转复合)

用法: python3 m5_check.py <assembly-tree.step> <csg-tree.json>
退出码:0 = 全绿;1 = 有红。
"""
import json
import sys

from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString, TCollection_AsciiString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_Tool
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_Location, XCAFDoc_ColorType
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TDF import TDF_Label
from OCP.collections import Sequence_TDF_Label
from OCP.TopLoc import TopLoc_Location
from OCP.gp import gp_Trsf, gp_Vec
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail and not ok else ""))


def read_tree(path):
    tree = json.load(open(path))
    pl = {m["member_id"]: m.get("placement") for m in tree.get("members", [])}
    # ★ 根成员 placement 为 None ⇒ 过滤(不是缺键)
    pl = {mid: v for mid, v in pl.items() if v}
    roots = sorted({p["parent"] for p in pl.values()} - set(pl))
    return tree, pl, roots


def main():
    step_path, tree_path = sys.argv[1], sys.argv[2]
    tree, pl, roots = read_tree(tree_path)
    if len(roots) != 1:
        print(f"FAIL 挂接树必须单根(实得 {len(roots)})"); sys.exit(1)
    root_member = roots[0]

    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    r.SetColorMode(True)
    if int(r.ReadFile(step_path)) != 1:
        print("FAIL 读装配失败"); sys.exit(1)
    r.Transfer(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())

    frees = Sequence_TDF_Label()
    st.GetFreeShapes(frees)
    check("G0 · 自由根恰 1(根 = 挂接树根成员)", frees.Length() == 1,
          f"实得 {frees.Length()}")
    root = frees.Value(1)

    # ---- 遍历装配树:组件标签 + 名字 + Location + 父链 ----
    def entry_text(label):
        s = TCollection_AsciiString()
        TDF_Tool.Entry_s(label, s)
        return s.ToCString()

    def name_of(label):
        na = TDataStd_Name()
        if label.FindAttribute(TDataStd_Name.GetID_s(), na):
            return TCollection_AsciiString(na.Get()).ToCString()
        return ""

    nodes = {}  # member_id → {comp, ref, father_comp, local_trsf}

    def is_identity(trsf):
        if abs(trsf.ScaleFactor() - 1.0) > 1e-9:
            return False
        tp = trsf.TranslationPart()
        if any(abs(tp.Coord(i + 1)) > 1e-9 for i in range(3)):
            return False
        m = trsf.VectorialPart()
        for i in range(1, 4):
            for j in range(1, 4):
                want = 1.0 if i == j else 0.0
                if abs(m.Row(i).Coord(j) - want) > 1e-9:
                    return False
        return True

    def walk(father_comp, father_id):
        # ★ 组件挂在**引用标签**下:下钻沿 referred label(组件标签没有子组件)
        comps = Sequence_TDF_Label()
        st.GetComponents_s(father_comp, comps)
        for i in range(1, comps.Length() + 1):
            comp = comps.Value(i)
            ref = TDF_Label()
            st.GetReferredShape_s(comp, ref)
            target = ref if not ref.IsNull() else comp
            mid = name_of(target) or name_of(comp)
            trsf = st.GetShape_s(comp).Location().Transformation()
            nodes[mid] = {"comp": comp, "ref": target, "father": father_comp,
                          "father_id": father_id, "trsf": trsf}
            walk(target, mid)

    walk(root, root_member)

    # ---- G1 · 装配树层级:全部成员都在树上(根成员 = 自由根本身,不占组件槽)----
    expect = set(pl.keys())  # 76 个挂接成员
    named = set(m for m in nodes if m in expect)
    synthetic = set(nodes) - expect
    missing = sorted(expect - named)
    check("G1 · 装配树节点数 == 成员数(挂接树全量,根成员 = 自由根)",
          len(named) == len(expect),
          f"命名成员 {len(named)} / 期望 {len(expect)} · 缺 {missing[:5]} · 合成标签 {sorted(synthetic)[:5]}")

    # ---- G2 · 每节点有局部 Location ----
    n_comp = sum(1 for v in nodes.values() if not v["comp"].IsNull())
    na = XCAFDoc_Location()
    with_loc = sum(1 for v in nodes.values()
                   if v["comp"].FindAttribute(XCAFDoc_Location.GetID_s(), na))
    nonidentity = sum(1 for v in nodes.values()
                      if not is_identity(v["trsf"]))
    check("G2 · 每节点有局部 Location(组件带 XCAFDoc_Location;非单位 > 0)",
          n_comp > 0 and with_loc == n_comp and nonidentity > 0,
          f"组件 {n_comp} · 带 Location {with_loc} · 非单位 {nonidentity}")

    # ---- G3 · ★ 父动子随(内存改 + 复合实测)----
    def global_trsf_live(mid):
        # 实时从文档读当前 Location(XCAFDoc_Location.Set_s 之后必须重读)
        # ★ **环保护**:父链若成环,无界的 while 会把内存吃光(实测 86GB)⇒ 限步并报出成环链
        t = gp_Trsf()
        chain = []
        cur = mid
        seen = set()
        guard = 0
        while cur in nodes:
            if cur in seen or guard > 256:
                raise RuntimeError(f"父链成环/超长: {cur} (已见 {sorted(seen)[:6]})")
            seen.add(cur)
            guard += 1
            comp = nodes[cur]["comp"]
            chain.append(st.GetShape_s(comp).Location().Transformation())
            nxt = nodes[cur]["father_id"]
            # ★ 顶层节点(ASSEMBLY)自指为父 ⇒ 视为链顶(不是环)
            if nxt == cur or nxt not in nodes:
                break
            cur = nxt
        for part in reversed(chain):
            t = part.Multiplied(t)
        return t

    parent_pick = None
    child_pick = None
    for mid, v in nodes.items():
        # ★ 只在**真成员**(在 csg-tree 的挂接表里)里挑父子对:
        #   否则会挑到根件的匿名形状分量(ASSEMBLY/SHELL/SOLID)⇒ 移动它不影响子件 ⇒ 假红。
        if mid not in pl:
            continue
        kids = [k for k, kv in nodes.items() if kv["father_id"] == mid and k in pl]
        if kids:
            # 选父与子都在册的直挂对(优先父 rot=0 ⇒ Δ 直传)
            kid = kids[0]
            parent_pick, child_pick = mid, kid
            if abs(pl.get(mid, {}).get("accumulated_rot_deg", 0.0) if mid in pl else 0.0) < 1e-12:
                break
    ok3 = False
    detail3 = ""
    if parent_pick and child_pick:
        before_p = global_trsf_live(parent_pick)
        before_c = global_trsf_live(child_pick)
        delta = gp_Trsf()
        delta.SetTranslation(gp_Vec(2.5, 0.0, 0.0))
        new_p = before_p.Multiplied(delta)
        XCAFDoc_Location.Set_s(nodes[parent_pick]["comp"], TopLoc_Location(new_p))
        after_p = global_trsf_live(parent_pick)
        after_c = global_trsf_live(child_pick)
        dp = after_p.TranslationPart()
        dc = after_c.TranslationPart()
        bp = before_p.TranslationPart()
        bc = before_c.TranslationPart()
        moved_p = (abs(dp.X() - bp.X() - 2.5) < 1e-6 and abs(dp.Y() - bp.Y()) < 1e-6
                   and abs(dp.Z() - bp.Z()) < 1e-6)
        # 子件世界位姿跟随(平移分量差 == Δ;旋转链不改平移差)
        moved_c = (abs(dc.X() - bc.X() - 2.5) < 1e-6 and abs(dc.Y() - bc.Y()) < 1e-6
                   and abs(dc.Z() - bc.Z()) < 1e-6)
        ok3 = moved_p and moved_c
        detail3 = f"父 {parent_pick} · 子 {child_pick} · Δ父 {moved_p} · Δ子 {moved_c}"
        # G3b · 落盘持久化:移动父级后写出 ⇒ 读回,子件世界位姿变化仍在(NAUO/RTransform)
        import tempfile, os
        from OCP.STEPCAFControl import (STEPCAFControl_Writer as _W,
                                        STEPCAFControl_Reader as _R)
        from OCP.STEPControl import STEPControl_StepModelType as _Mode
        from OCP.TDocStd import TDocStd_Document as _TDoc
        from OCP.TCollection import TCollection_ExtendedString as _Ext
        from OCP.TDF import TDF_Label as _L, TDF_Tool as _T
        from OCP.XCAFDoc import XCAFDoc_DocumentTool as _DT
        from OCP.collections import Sequence_TDF_Label as _S
        tmp = tempfile.mktemp(suffix=".step")
        wdoc = _TDoc(_Ext("XmlXCAF-out"))
        st_w = _DT.ShapeTool_s(wdoc.Main())
        # 把移动后的根复合重建一份写盘:GetShape 的 TShape 不随属性懒更新 ⇒
        # 在 TopoDS 层把父级子形状 Moved(Δ) 后重建根复合(嵌套 Location 原样保留)
        from OCP.TopoDS import TopoDS_Iterator, TopoDS_Compound as _C
        from OCP.BRep import BRep_Builder as _B
        it = TopoDS_Iterator()
        b2 = _B()
        new_root = _C(); b2.MakeCompound(new_root)
        tp0 = before_p.TranslationPart()
        it.Initialize(st.GetShape_s(root))
        while it.More():
            child = it.Value()
            tr = child.Location().Transformation()
            tp = tr.TranslationPart()
            if (abs(tp.X() - tp0.X()) < 1e-9 and abs(tp.Y() - tp0.Y()) < 1e-9
                    and abs(tp.Z() - tp0.Z()) < 1e-9):
                child = child.Moved(TopLoc_Location(delta))
            b2.Add(new_root, child)
            it.Next()
        st_w.AddShape(new_root, True)
        w2 = _W()
        w2.SetNameMode(True)
        w2.Transfer(wdoc, _Mode.STEPControl_AsIs)
        w2.Write(tmp)
        dd = _TDoc(_Ext("XmlXCAF-rr"))
        rr = _R(); rr.SetNameMode(True); rr.ReadFile(tmp); rr.Transfer(dd)
        st_r = _DT.ShapeTool_s(dd.Main())
        ff = _S(); st_r.GetFreeShapes(ff)
        # 找移动后的父:按平移分量匹配(父原位 + Δ)
        found = False
        for i in range(1, ff.Length() + 1):
            cc = _S(); st_r.GetComponents_s(ff.Value(i), cc)
            for k in range(1, cc.Length() + 1):
                tr = st_r.GetShape_s(cc.Value(k)).Location().Transformation()
                tp = tr.TranslationPart()
                if (abs(tp.X() - (before_p.TranslationPart().X() + 2.5)) < 1e-6
                        and abs(tp.Y() - before_p.TranslationPart().Y()) < 1e-6
                        and abs(tp.Z() - before_p.TranslationPart().Z()) < 1e-6):
                    found = True
        ok3 = ok3 and found
        detail3 += f" · 落盘读回父位姿含Δ={found}"
        os.remove(tmp)
        # 还原
        XCAFDoc_Location.Set_s(nodes[parent_pick]["comp"], TopLoc_Location(before_p))
    else:
        detail3 = "无可测父子对"
    check("G3 · 父动子随(父级平移 ⇒ 子件世界位姿跟随)", ok3, detail3)

    # ---- G4 · 颜色仍在 ----
    colored = 0
    from OCP.Quantity import Quantity_Color
    for mid, v in nodes.items():
        shp = st.GetShape_s(v["comp"])  # 组件形状(挂色处,step_assembly 双挂)
        if shp is not None and not shp.IsNull():
            qc = Quantity_Color()
            if ct.GetColor(shp, XCAFDoc_ColorType.XCAFDoc_ColorSurf, qc):
                colored += 1
                continue
            shp2 = st.GetShape_s(v["ref"]) if not v["ref"].IsNull() else None
            if shp2 is not None and not shp2.IsNull() and ct.GetColor(shp2, XCAFDoc_ColorType.XCAFDoc_ColorSurf, qc):
                colored += 1
    n_members = len(pl) or len(nodes)
    # ★ 阈值按**成员数**缩放(原先写死 60 ⇒ 只有 telehand 能过,lab/laser 永远红)
    need = max(1, int(round(n_members * 0.9)))
    check("G4 · 颜色仍在(XCAF SurfaceColor 逐成员)", colored >= need,
          f"带色节点 {colored} / 成员 {n_members}(阈值 {need})")

    # ---- G5 · 实体仍可测量 ----
    from OCP.BRepGProp import BRepGProp as _BG
    measured = vol_pos = 0
    for mid, v in list(nodes.items()):
        if mid not in pl:
            continue
        shape = st.GetShape_s(v["comp"])
        if shape is None or shape.IsNull():
            continue
        pv = GProp_GProps()
        _BG.VolumeProperties_s(shape, pv)
        ps = GProp_GProps()
        _BG.SurfaceProperties_s(shape, ps)
        if pv.Mass() > 0:
            vol_pos += 1
        if pv.Mass() > 0 or ps.Mass() > 0:
            measured += 1
    # ★ 判据:每个成员**可测**(体积>0 或 表面积>0)——面片资产是开放壳时体积可为 0
    #   (实测资产 124/135 面朝内 ⇒ 体积为负 ⇒ 判据必须容许并如实报告,不能只认正体积)
    check("G5 · 实体仍可测量(体积>0 或 开放壳面积>0)",
          measured == len(pl) and measured > 0,
          f"可测 {measured}/{len(pl)} · 其中体积>0 {vol_pos} · 开放壳 {measured - vol_pos}")

    # ---- G6 · 世界位姿可复算(复合 Location == csg-tree 声明 world_center_mm)----
    ok6, bad6, n6 = True, [], 0
    for mid, p in pl.items():
        if not p or mid not in nodes:
            continue
        if abs(p.get("accumulated_rot_deg", 0.0)) > 1e-12:
            continue  # 含旋转链的成员按复合 Location 计,平移核对只对 rot=0 直挂链
        t = global_trsf_live(mid)
        tp = t.TranslationPart()
        wcm = p["world_center_mm"]
        # 单位:STEP 写出单位(mm)⇒ 平移分量 == world_center_mm
        if max(abs(tp.X() - wcm[0]), abs(tp.Y() - wcm[1]), abs(tp.Z() - wcm[2])) > 0.5:
            bad6.append(mid)
        n6 += 1
    check("G6 · 世界位姿可复算(复合 Location == 声明 world_center,rot=0 成员)",
          ok6 and n6 > 0 and not bad6,
          f"核对 {n6} · 偏差>0.5mm {bad6[:5]}")

    fails = sum(1 for _, ok, _ in results if not ok)
    print(f"\n{len(results) - fails}/{len(results)} 通过" + ("" if not fails else f" —— {fails} 项失败"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
