#!/usr/bin/env python3
"""M5 · 真装配 STEP 生成器(XCAF 层级变换;task-41)。

读取 mesh-export 生成的 **世界烘焙** assembly.step(NAUO=单位变换 —— 诚实缺口)
与 csg-tree.json 的 **挂接树逐成员局部变换表**(parent/frame/offset_m/
world_center_mm/accumulated_rot_deg/joint_axis)⇒

  1. 每成员几何**回退成局部坐标**:local = R(axis,−rot) ∘ T(−world_center) 施于世界形状;
  2. 按挂接树组 **TopoDS 嵌套复合**(每成员 = 子复合 + 局部 Location
     L_x = R_p⁻¹ ∘ T(wc_x − wc_p) ∘ R_x;rot=0 时退化为纯平移)⇒ 复合重建 = 原世界位姿;
  3. XCAFDoc_ShapeTool.AddShape(tree, makeAssembly=True) ⇒ **NAUO + 层级 Location**
     (实测:嵌套复合 + Location 是本 OCCT 版本唯一能活过写出/读回的装配路径;
      组件标签式 AddComponent 会被 writer 丢弃 —— 已实测,记录在落地稿);
  4. 逐成员命名 + 颜色(csg-tree color_rgb ⇒ XCAF SurfaceColor,挂在组件形状与
     引用标签两处)⇒ STEPCAFControl_Writer 写出 assembly-tree.step ⇒ **父动子随**。

用法:
  python3 step_assembly.py <assembly.step> <csg-tree.json> <out.step> [uncovered.json]

轨口径(写进 m5 落地稿):
  · assembly.step(平铺·世界坐标)= 现行交换形态(既有 S1–S7 机检不变,不动);
  · assembly-tree.step(层级·局部坐标 + Location)= M5 **装配层级**形态(本工具);
  · OBJ/PLY(世界坐标)= 渲染/证据轨,不动。
诚实边界:面片资产在 STEP 里仍是"每三角一平面"(真解析面需 M2 精确档);
本工具只解决**装配层级**,不改任何几何表面。
"""
import json
import sys
import os as _os

from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString, TCollection_AsciiString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorType
from OCP.STEPCAFControl import STEPCAFControl_Reader, STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_StepModelType
from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS_Compound
from OCP.BRep import BRep_Builder
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.gp import gp_Trsf, gp_Vec, gp_Ax1, gp_Pnt, gp_Dir
from OCP.collections import Sequence_TDF_Label


def set_name(label, name):
    TDataStd_Name.Set_s(label, TCollection_ExtendedString(name.encode("utf-8")))


def trsf_translate(v):
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(*v))
    return t


def trsf_rotate(axis, deg):
    a = [1.0 if axis == "x" else 0.0, 1.0 if axis == "y" else 0.0,
         1.0 if axis == "z" else 0.0]
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(*a)), deg * 3.141592653589793 / 180.0)
    return t


def rot_of(p):
    if not p or abs(p.get("accumulated_rot_deg", 0.0)) < 1e-12:
        return None
    return trsf_rotate(p.get("joint_axis", "z"), p["accumulated_rot_deg"])


def same_trsf(a, b, tol=1e-9):
    pa, pb = a.TranslationPart(), b.TranslationPart()
    if any(abs(pa.Coord(i + 1) - pb.Coord(i + 1)) > tol for i in range(3)):
        return False
    va, vb = a.VectorialPart(), b.VectorialPart()
    for i in range(1, 4):
        row_a = va.Row(i)
        row_b = vb.Row(i)
        for j in range(1, 4):
            if abs(row_a.Coord(j) - row_b.Coord(j)) > 1e-7:
                return False
    return True


def _rotate_vec(trsf, v):
    """gp_Trsf 施于向量(不含平移;用于把世界系爆炸向量转入成员局部系)。"""
    vn = gp_Vec(*v).Transformed(trsf)
    return [vn.X(), vn.Y(), vn.Z()]


def run(step_in, tree_path, step_out, explode_map=None, uncovered_path=None, quiet=False,
        flat=False):
    """explode_map: {member_id: (world_dir_mm[3], distance_mm)} —— M8b 爆炸图用(可选)。
    非空时每个成员的组件 Location 追加 L_x ∘ T(R_x⁻¹·dir·dist)(装配轴向外推)。"""
    explode_map = explode_map or {}
    tree = json.load(open(tree_path))
    members = {m["member_id"]: m for m in tree.get("members", [])}
    # ★ 根成员没有 placement ⇒ 值是 None(不是缺键)⇒ 过滤掉
    pl = {
        mid: m.get("placement")
        for mid, m in members.items()
        if m.get("placement")
    }
    # 根 = 挂接树里被引用为 parent、自身无 placement 的成员(索引里没有几何)
    roots = sorted({p["parent"] for p in pl.values()} - set(pl))
    if len(roots) != 1:
        print(f"ERROR:挂接树必须单根(实得 {len(roots)}: {roots[:5]})"); sys.exit(2)
    root_member = roots[0]
    members.setdefault(root_member, {"member_id": root_member})
    children = {}
    for mid, p in pl.items():
        children.setdefault(p["parent"], []).append(mid)

    # ---- ① 读平铺 STEP(世界烘焙;名字 → 世界形状)----
    # ★★ **完整性前置校验(2026-12-24)**:STEP 文件若**正被另一进程重写** ⇒
    #   读到的是**半截** ⇒ ⇒ OCCT 只报「Unexpected end of file」⇒ ⇒ 看起来像文件坏了,
    #   其实只是**竞态**。⇒ ⇒ 先查尾标记 `END-ISO-10303-21;` ⇒ 不完整就**等一下再读**,
    #   仍不完整则给出**明确诊断**(是竞态,不是文件损坏)⇒ ⇒ 别再误判。
    import time as _time
    _tail_ok = False
    for _try in range(6):
        try:
            with open(step_in, "rb") as _fh:
                _fh.seek(max(0, _os.path.getsize(step_in) - 64))
                _tail = _fh.read().decode("utf-8", "ignore")
            _tail_ok = "END-ISO-10303-21;" in _tail
        except OSError:
            _tail_ok = False
        if _tail_ok:
            break
        print(f"WARN:{step_in} 尾标记缺失(第 {_try + 1}/6 次)⇒ 文件可能正被重写 ⇒ 等 2 s 重试")
        _time.sleep(2)
    if not _tail_ok:
        print(f"ERROR:读 {step_in} 失败 —— 文件**不完整**(尾标记 END-ISO-10303-21; 缺失)")
        print(f"      ⇒ 这是**竞态**(别的进程正在重写该 STEP),不是文件损坏")
        print(f"      ⇒ 查:谁在写它(通常是 mesh-export / assembly_pack)⇒ 等它写完再跑")
        sys.exit(2)
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    if int(r.ReadFile(step_in)) != 1:
        print(f"ERROR:读 {step_in} 失败(尾标记齐全 ⇒ 是内容问题,不是竞态)"); sys.exit(2)
    r.Transfer(doc)
    st_in = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    frees = Sequence_TDF_Label()
    st_in.GetFreeShapes(frees)
    solids = {}
    for i in range(1, frees.Length() + 1):
        comps = Sequence_TDF_Label()
        st_in.GetComponents_s(frees.Value(i), comps)
        for k in range(1, comps.Length() + 1):
            comp = comps.Value(k)
            ref = TDF_Label()
            st_in.GetReferredShape_s(comp, ref)
            target = ref if not ref.IsNull() else comp
            na = TDataStd_Name()
            if target.FindAttribute(TDataStd_Name.GetID_s(), na):
                name = TCollection_AsciiString(na.Get()).ToCString()
                solids[name] = st_in.GetShape_s(comp)

    # ---- ② 局部几何(逆刚体变换回退)----
    def _reverse_if_inward(shape):
        """面朝内(体积<0)的形状 ⇒ 尝试翻转朝向;不可行则返回 False(调用方如实登记 uncovered)。"""
        try:
            from OCP.BRepGProp import BRepGProp as _BG
            from OCP.GProp import GProp_GProps as _GP
            from OCP.BRepTools import BRepTools_Modifier
            from OCP.TopAbs import TopAbs_REVERSED
            from OCP.TopExp import TopExp_Explorer
            from OCP.TopAbs import TopAbs_FACE
            pv = _GP()
            _BG.VolumeProperties_s(shape, pv)
            if pv.Mass() >= 0:
                return True
            mod = BRepTools_Modifier()
            exp = TopExp_Explorer(shape, TopAbs_FACE)
            while exp.More():
                mod.Orientation(exp.Current(), TopAbs_REVERSED)
                exp.Next()
            mod.Modify(shape, True)
            pv2 = _GP()
            _BG.VolumeProperties_s(shape, pv2)
            return pv2.Mass() >= 0
        except Exception:
            return False

    def local_shape_of(mid):
        p = pl.get(mid)
        wc = p["world_center_mm"] if p else [0.0] * 3
        rot = p.get("accumulated_rot_deg", 0.0) if p else 0.0
        axis = p.get("joint_axis", "z") if p else "z"
        inv = trsf_rotate(axis, -rot).Multiplied(
            trsf_translate([-wc[0], -wc[1], -wc[2]]))
        names = sorted(n for n in solids if n == mid or n.startswith(f"{mid}_leaf"))
        b = BRep_Builder()
        comp = TopoDS_Compound()
        b.MakeCompound(comp)
        for n in names:
            local = BRepBuilderAPI_Transform(solids[n], inv, True).Shape()
            # ★ 面朝内(源网格朝向反)⇒ 尝试翻正;翻不了就**如实登记**(不静默输出内翻实体)
            try:
                from OCP.BRepGProp import BRepGProp as _BG
                from OCP.GProp import GProp_GProps as _GP
                pv = _GP()
                _BG.VolumeProperties_s(local, pv)
                if pv.Mass() < 0:
                    if _reverse_if_inward(local):
                        pass
                    else:
                        uncovered.append(f"{mid}: 源网格面朝内(体积为负)且无法翻正 ⇒ 如实登记")
            except Exception:
                pass
            b.Add(comp, local)
        return comp if names else None

    # ---- ③ 局部 Location:L_x = R_p⁻¹ ∘ T(wc_x − wc_p) ∘ R_x ----
    def local_location(mid):
        p = pl[mid]
        parent = p["parent"]
        wc = p["world_center_mm"]
        wcp = (pl.get(parent) or {}).get("world_center_mm", [0.0, 0.0, 0.0])
        loc = trsf_translate([wc[0] - wcp[0], wc[1] - wcp[1], wc[2] - wcp[2]])
        rx = rot_of(p)
        if rx is not None:
            loc = loc.Multiplied(rx)
        rp = rot_of(pl.get(parent))
        if rp is not None:
            loc = rp.Inverted().Multiplied(loc)
        if mid in explode_map:
            dvec, dist = explode_map[mid]
            rx = rot_of(p)
            d = [dvec[i] * dist for i in range(3)]
            if rx is not None:
                d = _rotate_vec(rx, d)
            loc = loc.Multiplied(trsf_translate(d))
        return loc

    # ---- ④ 后序组嵌套复合(子复合先建;父复合把子复合按 L_x 收进来)----
    node_shapes = {}
    uncovered = []
    sys.setrecursionlimit(10000)

    def build_node(mid):
        if mid in node_shapes:
            return node_shapes[mid]
        b = BRep_Builder()
        comp = TopoDS_Compound()
        b.MakeCompound(comp)
        local = local_shape_of(mid)
        if local is not None:
            b.Add(comp, local)
        elif mid != root_member:
            uncovered.append(f"{mid}:无 STEP 实体(无形成员)⇒ 纯装配节点")
        for child in children.get(mid, []):
            build_node(child)
            moved = node_shapes[child].Moved(TopLoc_Location(local_location(child)))
            b.Add(comp, moved)
        node_shapes[mid] = comp
        return comp

    build_node(root_member)

    # ---- ⑤ 进 XCAF:AddShape(tree, makeAssembly=True) ⇒ NAUO + 层级 ----
    out_doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    st = XCAFDoc_DocumentTool.ShapeTool_s(out_doc.Main())
    ct = XCAFDoc_DocumentTool.ColorTool_s(out_doc.Main())
    if flat:
        # ★ M8c:动态 CAD 交付口径 —— **顶层直接子 == 全部成员**(扁平装配),
        #   每成员 Location = 复合世界位姿 W_x = W_parent ∘ L_x(父动子随由位姿表驱动,
        #   m5 层级装配(嵌套)仍走 flat=False 的既有路径 —— 两条产物、两种读法)。
        world = {}
        def world_trsf(mid):
            if mid in world:
                return world[mid]
            p = pl.get(mid)
            if not p:
                world[mid] = gp_Trsf()
                return world[mid]
            wp = world_trsf(p["parent"])
            world[mid] = wp.Multiplied(local_location(mid))
            return world[mid]
        b = BRep_Builder()
        rootc = TopoDS_Compound()
        b.MakeCompound(rootc)
        flat_order = []   # ★ 成员加入顺序(命名兜底配对用;主匹配走变换相等)
        for mid in node_shapes:
            # ★ 扁平:每成员只放**自身**局部 solids(子件在顶层各有自己的组件 ⇒ 不重复几何)
            # ★ M8c 裁决:无几何成员(如场景容器 scenario_cond,**树外成员**)不产生组件 ——
            #   空 compound 写成组件 = 交付里多一个 (0,0,0) 空件(实测 telehand 84 vs 83);
            #   修在建组件这一步,不是特判 telehand(任何 app 的无几何成员都跳过)。
            names = sorted(n for n in solids if n == mid or n.startswith(f"{mid}_leaf"))
            # ★ 2026-12-14 修正(M8c 误伤):原判据还有 `or mid == root_member` ⇒ 把**有实体的真根**
            #   (lab rack_01 / laser bench / coffee machine —— 都在 tree members 内、solid_count=1)
            #   一并跳过 ⇒ 顶层组件少 1(实测 14/15、12/13、15/16)⇒ 交付 STEP 结构门禁 E1 红。
            #   正确判据只有一条:**没有实体就不出组件**。telehand 的根 scenario_cond 是**树外**容器、
            #   本就无实体 ⇒ 由 `not names` 覆盖 ⇒ 去掉 root 特判对它零影响(不引入 84/83 回归)。
            if not names:
                continue
            own = BRep_Builder()
            mc = TopoDS_Compound()
            own.MakeCompound(mc)
            p = pl.get(mid)
            wc = p["world_center_mm"] if p else [0.0] * 3
            rot = p.get("accumulated_rot_deg", 0.0) if p else 0.0
            axis = p.get("joint_axis", "z") if p else "z"
            inv = trsf_rotate(axis, -rot).Multiplied(trsf_translate([-wc[0], -wc[1], -wc[2]]))
            for n in names:
                local = BRepBuilderAPI_Transform(solids[n], inv, True).Shape()
                own.Add(mc, local)
            b.Add(rootc, mc.Moved(TopLoc_Location(world_trsf(mid))))
            flat_order.append(mid)   # ★ 加入顺序 == 顶层组件顺序(命名按序号对应,不用变换相等)
        root_label = st.AddShape(rootc, True)
        set_name(root_label, root_member)
        world_tr = {mid: world_trsf(mid) for mid in node_shapes}
        cs = Sequence_TDF_Label()
        st.GetComponents_s(root_label, cs)
        used = set()
        # ★ 匹配优先级:**根优先**。根的世界变换 = 单位变换,任何"恰好在原点且无旋转"的成员
        #   都与它同变换 ⇒ 根先挑 ⇒ 不会把根的名字发给别的成员。
        #   实测四台里没有成员的世界变换是单位变换 ⇒ 根独占(根此前被整体跳过,连名字都没有)。
        match_order = ([root_member] if root_member in world_tr else []) + \
                      [m for m in world_tr if m != root_member]
        unmatched_comps = []
        for i in range(1, cs.Length() + 1):
            comp = cs.Value(i)
            trsf = st.GetShape_s(comp).Location().Transformation()
            match = None
            for mid in match_order:
                if mid in used:
                    continue
                if same_trsf(trsf, world_tr[mid]):
                    match = mid
                    break
            if match is None:
                unmatched_comps.append(comp)
                continue
            used.add(match)
            ref = TDF_Label()
            st.GetReferredShape_s(comp, ref)
            target = ref if not ref.IsNull() else comp
            set_name(target, match)
            col = members.get(match, {}).get("color_rgb")
            if col and len(col) == 3:
                qc = Quantity_Color(col[0], col[1], col[2], Quantity_TOC_RGB)
                ct.SetColor(st.GetShape_s(comp), qc, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
                if not ref.IsNull():
                    ct.SetColor(st.GetShape_s(ref), qc, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
        # ★ 兜底配对:若仍有成员没配到组件、仍有组件没配到成员(数量相等)⇒ 按加入顺序配对。
        #   只影响**名字归属**(位置由组件自身 Location 决定,不受影响)⇒ 保证交付里名字齐全。
        left_members = [m for m in flat_order if m not in used]
        if len(left_members) == len(unmatched_comps):
            for mid, comp in zip(left_members, unmatched_comps):
                used.add(mid)
                ref = TDF_Label()
                st.GetReferredShape_s(comp, ref)
                target = ref if not ref.IsNull() else comp
                set_name(target, mid)
                col = members.get(mid, {}).get("color_rgb")
                if col and len(col) == 3:
                    qc = Quantity_Color(col[0], col[1], col[2], Quantity_TOC_RGB)
                    ct.SetColor(st.GetShape_s(comp), qc, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
                    if not ref.IsNull():
                        ct.SetColor(st.GetShape_s(ref), qc, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
        # 扁平模式无子层可装饰;摘要按扁平口径
        n_geo = sum(1 for mid in pl
                    if any(n == mid or n.startswith(f"{mid}_leaf") for n in solids))
        summary = {"members": len(members), "members_with_geometry": n_geo,
                   "solids_source": len(solids), "root": root_member, "mode": "flat",
                   "rot_nonzero_members": sum(1 for p in pl.values()
                                              if p and abs(p.get("accumulated_rot_deg", 0.0)) > 1e-12)}
        print(json.dumps(summary, ensure_ascii=False))
        if uncovered_path:
            with open(uncovered_path, "w", encoding="utf-8") as fh:
                json.dump({"uncovered": uncovered}, fh, ensure_ascii=False, indent=2)
        w = STEPCAFControl_Writer()
        w.SetNameMode(True)
        w.SetColorMode(True)
        w.Transfer(out_doc, STEPControl_StepModelType.STEPControl_AsIs)
        w.Write(step_out)
        print(f"step_assembly:{step_out} · 扁平成员 {len(members)} · 带几何 {n_geo}")
        return None
    root_label = st.AddShape(node_shapes[root_member], True)
    set_name(root_label, root_member)

    # ⑥ 命名 + 挂色:**按分量顺序**匹配回成员(构造时顺序已知 ⇒ 确定性)。
    #    ★ 旧实现按"变换相等"匹配 —— 平铺 STEP 里是**世界**变换,而 local_location 给的是
    #    **父级相对**偏移 ⇒ 多数匹配不上 ⇒ 名字/颜色没挂上(laser 的 M5 G3 就是这么失败的:
    #    检查器找不到成员父子对,挑了 ASSEMBLY/SOLID)。
    def decorate(label, mid):
        """命名 + 挂色。**位移匹配优先**(权威),匹配不上的按**分量顺序**兜底。"""
        kids = children.get(mid, [])
        if not kids:
            return
        cs = Sequence_TDF_Label()
        st.GetComponents_s(label, cs)
        used = set()
        matched = {}
        # ① 先按局部位移认领
        for i in range(1, cs.Length() + 1):
            comp = cs.Value(i)
            try:
                trsf = st.GetShape_s(comp).Location().Transformation()
            except Exception:
                continue
            for kid in kids:
                if kid in used:
                    continue
                try:
                    if same_trsf(trsf, local_location(kid)):
                        matched[i] = kid
                        used.add(kid)
                        break
                except Exception:
                    continue
        # ② 位移没认到的 ⇒ 按分量顺序兜底(分量 1 = 自身形状,2.. = 子件)
        free_idx = [i for i in range(1, cs.Length() + 1) if i not in matched]
        for kid in kids:
            if kid in used:
                continue
            pos = kids.index(kid) + 2
            if pos in free_idx:
                matched[pos] = kid
                used.add(kid)
                free_idx.remove(pos)
        for i, kid in sorted(matched.items()):
            comp = cs.Value(i)
            ref = TDF_Label()
            st.GetReferredShape_s(comp, ref)
            target = ref if not ref.IsNull() else comp
            set_name(target, kid)
            set_name(comp, kid)
            col = members.get(kid, {}).get("color_rgb")
            if col and len(col) == 3:
                qc = Quantity_Color(col[0], col[1], col[2], Quantity_TOC_RGB)
                try:
                    ct.SetColor(st.GetShape_s(comp), qc, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
                except Exception:
                    pass
                if not ref.IsNull():
                    try:
                        ct.SetColor(st.GetShape_s(ref), qc, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
                    except Exception:
                        pass
            decorate(target, kid)

    decorate(root_label, root_member)

    # ---- ⑦ 写出 ----
    w = STEPCAFControl_Writer()
    w.SetNameMode(True)
    w.SetColorMode(True)
    w.Transfer(out_doc, STEPControl_StepModelType.STEPControl_AsIs)
    w.Write(step_out)

    n_geo = sum(1 for mid in pl
                if any(n == mid or n.startswith(f"{mid}_leaf") for n in solids))
    summary = {
        "members": len(members),
        "members_with_geometry": n_geo,
        "solids_source": len(solids),
        "root": root_member,
        "rot_nonzero_members": sum(1 for p in pl.values()
                                   if p and abs(p.get("accumulated_rot_deg", 0.0)) > 1e-12),
    }
    print(json.dumps(summary, ensure_ascii=False))
    if uncovered_path:
        with open(uncovered_path, "w", encoding="utf-8") as fh:
            json.dump({"uncovered": uncovered}, fh, ensure_ascii=False, indent=2)
    print(f"step_assembly:{step_out} · 成员 {len(members)} · 带几何 {n_geo} · "
          f"纯装配节点 {len(uncovered)}")


def main():
    step_in, tree_path, step_out = sys.argv[1], sys.argv[2], sys.argv[3]
    uncovered_path = sys.argv[4] if len(sys.argv) > 4 else None
    run(step_in, tree_path, step_out, uncovered_path=uncovered_path)


if __name__ == "__main__":
    main()
